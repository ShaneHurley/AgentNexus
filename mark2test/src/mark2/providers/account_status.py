"""Bounded account/usage metadata, without inference, token export or auth-mode overrides."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import tempfile
import time

from ..contracts import validate
from ..errors import Mark2Error, require
from ..util import canonical, digest

CONFIG_KEYS = {'executable', 'expected_version', 'model', 'expected_executable_sha256', 'catalog_path', 'expected_catalog_sha256', 'reasoning_effort'}
METADATA_VERSIONS = {'codex-cli 0.164.0-alpha.11.1', 'codex-cli 0.165.0-alpha.1.2'}
# This small metadata client never creates a thread/turn or enables model tools.
# Keep the user's auth store/method intact. In particular there is no forced
# login method, credential-store change, HOME override, login or logout command.
STARTUP = ('app-server', '--listen', 'stdio://', '--strict-config',
           '-c', 'model_provider="openai"', '-c', 'mcp_servers={}', '-c', 'plugins={}',
           '-c', 'apps={_default={enabled=false}}', '-c', 'features.apps=false',
           '-c', 'features.plugins=false', '-c', 'features.hooks=false', '-c', 'features.mcp_2026_07_28=false',
           '-c', 'features.daemon_auto_start=false')


def configuration(provider):
    value = {key: str(getattr(provider, key)) if key in {'catalog_path'} else getattr(provider, key) for key in CONFIG_KEYS}
    return value


def transport_pin(config):
    require(isinstance(config, dict) and set(config) == CONFIG_KEYS, 'PROVIDER_CONFIG', 'Metadata requires exact executable/catalog/model/effort pins')
    require(isinstance(config['model'],str) and 0 < len(config['model']) <= 200, 'PROVIDER_CONFIG', 'Model pin must be a bounded nonempty string')
    require(isinstance(config['expected_version'],str) and isinstance(config['reasoning_effort'],str) and config['expected_version'] in METADATA_VERSIONS and config['reasoning_effort'] in {'low','medium','high'}, 'STATUS_UNSUPPORTED', 'Metadata protocol version/effort is unqualified')
    for key in ('executable', 'catalog_path'):
        require(isinstance(config[key], str) and len(config[key]) <= 4096 and Path(config[key]).is_absolute(), 'PROVIDER_CONFIG', 'Transport paths must be explicit and absolute')
    for key in ('expected_executable_sha256','expected_catalog_sha256'):
        require(isinstance(config[key],str) and len(config[key]) == 64 and all(c in '0123456789abcdef' for c in config[key]), 'PROVIDER_CONFIG', 'Transport SHA-256 pins must be explicit')
    return digest(config)


def identity(auth):
    return {key:auth[key] for key in ('authentication_method','billing_route','opaque_account_id','opaque_workspace_id')}


def _account_fingerprint(account):
    if not isinstance(account, dict):
        return {'method':'none','owner':None}
    method = {'chatgpt':'chatgpt','apiKey':'api_key'}.get(account.get('type'),'unknown')
    owner = account.get('email')
    return {'method':method,'owner':owner.strip().lower() if isinstance(owner,str) and owner.strip() else None}


def normalize(project_id, config, route, account_response, quota_response, *, observed_at=None, refresh=False, source_environment=None):
    """Sanitize a complete read. Sparse notifications are never eligibility evidence."""
    stamp = observed_at or datetime.now(timezone.utc)
    require(stamp.tzinfo is not None, 'OBSERVATION_TIME', 'Observation time requires a timezone')
    transport = transport_pin(config)
    require(route.get('provider') == 'codex_cli' and route.get('model') == config['model'] and route.get('billing') == 'subscription', 'ROUTE_PIN', 'Metadata must observe the intended subscription transport')
    buckets = route.get('quota_bucket_ids')
    require(isinstance(buckets,list) and 0 < len(buckets) <= 16 and len(set(buckets)) == len(buckets) and all(isinstance(key,str) and 0 < len(key) <= 100 for key in buckets), 'QUOTA_MAPPING', 'Qualified route must declare its applicable quota bucket IDs')
    coverage = route.get('quota_requirements', {bucket:['primary','secondary','spend_control'] for bucket in buckets})
    require(isinstance(coverage,dict) and set(coverage) == set(buckets) and all(isinstance(kinds,list) and 'primary' in kinds and len(set(kinds)) == len(kinds) and set(kinds) <= {'primary','secondary','spend_control','individual'} for kinds in coverage.values()), 'QUOTA_MAPPING', 'Route must declare exact applicable window/control coverage')
    account = _account_fingerprint(account_response.get('account'))
    account_id = quota_response.get('accountId')
    opaque = digest({'project_id':project_id,'account_id':account_id,'owner':account['owner']}) if account['method'] == 'chatgpt' and isinstance(account_id,str) and account_id else None
    method = account['method']
    auth = {'schema':'auth-observation/v1','provider':'codex_cli','adapter_version':'account-status/1',
            'authentication_method':method, 'billing_route':'subscription' if method == 'chatgpt' else 'api' if method == 'api_key' else 'unknown',
            'opaque_account_id':opaque, 'opaque_workspace_id':None, 'observed_at':stamp.isoformat(),
            'confidence':'confirmed_method' if method == 'chatgpt' else 'unverified', 'expires_at':(stamp+timedelta(seconds=120)).isoformat(),
            'refresh_status':'valid' if method == 'chatgpt' else 'interactive_required' if method == 'none' else 'unknown'}
    validate(auth)
    windows = []
    def add(key, status, *, used=None, reset=None, duration=None):
        reset_text = None
        if type(reset) is int and reset >= 0:
            try:reset_text = datetime.fromtimestamp(reset,timezone.utc).isoformat()
            except (ValueError,OverflowError,OSError):pass
        windows.append({'id':key,'status':status,'used_percent':used,'reset_at':reset_text,'duration_minutes':duration})
    ordinary = quota_response.get('ordinaryUsageAllowed')
    if type(ordinary) is not bool:ordinary = None
    add('account:ordinary_usage', 'available' if ordinary is True else 'limited' if ordinary is False else 'unknown')
    multi = quota_response.get('rateLimitsByLimitId')
    for bucket in buckets:
        snapshot = multi.get(bucket) if isinstance(multi,dict) else quota_response.get('rateLimits')
        if not isinstance(snapshot,dict) or (not isinstance(multi,dict) and snapshot.get('limitId') != bucket):
            add(bucket+':missing','unknown');continue
        found = False
        for label in ('primary','secondary'):
            window = snapshot.get(label)
            if window is None:
                if label in coverage[bucket]:add(bucket+':'+label,'unknown')
                continue
            found = True
            used = window.get('usedPercent') if isinstance(window,dict) else None
            valid = type(used) is int and 0 <= used <= 1000
            duration = window.get('windowDurationMins') if isinstance(window,dict) else None
            if type(duration) is not int or duration <= 0:duration = None
            add(bucket+':'+label, 'available' if valid and used < 100 else 'limited' if valid else 'unknown',
                used=used if valid else None, reset=window.get('resetsAt') if isinstance(window,dict) else None, duration=duration)
        if not found:add(bucket+':windows','unknown')
        individual = snapshot.get('individualLimit')
        if individual is not None:
            remaining = individual.get('remainingPercent') if isinstance(individual,dict) else None
            valid = type(remaining) is int and 0 <= remaining <= 100
            add(bucket+':individual','available' if valid and remaining > 0 else 'limited' if valid else 'unknown',
                used=100-remaining if valid else None,reset=individual.get('resetsAt') if isinstance(individual,dict) else None)
        elif 'individual' in coverage[bucket]:add(bucket+':individual','unknown')
        spend = snapshot.get('spendControlReached')
        if type(spend) is bool:add(bucket+':spend_control','limited' if spend else 'available')
        elif 'spend_control' in coverage[bucket]:add(bucket+':spend_control','unknown')
        reached = snapshot.get('rateLimitReachedType')
        if reached is not None:add(bucket+':backend_limit','limited' if isinstance(reached,str) and reached else 'unknown')
    reasons = []
    if method != 'chatgpt':reasons.append('AUTH_INTERACTIVE_REQUIRED' if method == 'none' else 'BILLING_ROUTE')
    if opaque is None:reasons.append('ACCOUNT_UNKNOWN')
    if any(window['status'] == 'unknown' for window in windows):reasons.append('QUOTA_UNKNOWN')
    if any(window['status'] == 'limited' for window in windows):reasons.append('QUOTA_LIMITED')
    route_pin = {'route_id':route['id'],'provider':'codex_cli','model':config['model'],'effort':config['reasoning_effort'],
                 'billing':'subscription','route_manifest_hash':digest(route),'transport_hash':transport,'quota_bucket_ids':buckets}
    source_context = auth_source_context(os.environ if source_environment is None else source_environment)
    pin = digest({'route':route_pin,'auth':identity(auth),'source_context':source_context})
    limited = [window['reset_at'] for window in windows if window['status'] == 'limited']
    recheck = max(limited) if limited and all(limited) else None
    return validate({'schema':'provider-observation/v1','project_id':project_id,'route_pin':route_pin,'auth':auth,'identity_pin':pin,
                     'source_context':source_context,'observed_at':stamp.isoformat(),'valid_until':(stamp+timedelta(seconds=120)).isoformat(),
                     'ordinary_usage_allowed':ordinary,'quota_windows':windows,'eligibility':'available' if not reasons else 'interactive_required' if 'AUTH_INTERACTIVE_REQUIRED' in reasons else 'limited' if 'QUOTA_LIMITED' in reasons else 'unknown',
                     'blockers':reasons,'possible_recheck_at':recheck,'refresh_requested':refresh,'workspace_identity':'unavailable','model_entitlement':'not_tested'})


class CodexMetadataClient:
    def __init__(self, config, *, timeout=15):
        self.config = dict(config)
        transport_pin(self.config)
        require(type(timeout) in (int,float) and 0 < timeout <= 30, 'STATUS_BOUND', 'Metadata timeout must be bounded')
        self.timeout = timeout

    def _check_pins(self, deadline):
        path = Path(self.config['executable'])
        require(path.is_file() and path.stat().st_size <= 512_000_000 and os.access(path,os.X_OK), 'TRANSPORT_CHANGED', 'Metadata executable is unavailable or exceeds the pinning bound')
        hashed = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1_000_000),b''):
                require(time.monotonic() < deadline, 'STATUS_TIMEOUT', 'Executable pinning exhausted the metadata time allowance')
                hashed.update(chunk)
        require(hashed.hexdigest() == self.config['expected_executable_sha256'], 'TRANSPORT_CHANGED', 'Metadata executable differs from the approved transport')
        catalog = Path(self.config['catalog_path'])
        require(catalog.is_file() and catalog.stat().st_size <= 1_000_000 and hashlib.sha256(catalog.read_bytes()).hexdigest() == self.config['expected_catalog_sha256'], 'TRANSPORT_CHANGED', 'Metadata catalog differs from the approved transport')

    def observe(self, project_id, route, *, refresh=False):
        deadline = time.monotonic()+self.timeout
        self._check_pins(deadline)
        env = {key:value for key,value in os.environ.items() if key in {'HOME','CODEX_HOME','USER','LOGNAME','PATH','TMPDIR','LANG'}}
        with tempfile.TemporaryDirectory(prefix='mark2-account-status-') as directory:
            try:
                from ..workers.base import execute_argv
                remaining = deadline-time.monotonic()
                require(remaining > 0, 'STATUS_TIMEOUT', 'Metadata allowance expired before the version probe')
                version = execute_argv([self.config['executable'],'--version'],directory,min(5,remaining),max_output_bytes=16384)
                require(not version['truncated'], 'STATUS_BOUND', 'Metadata version probe exceeded its output ceiling')
                require(version['outcome'] == 'final', 'STATUS_TIMEOUT', 'Metadata version probe exhausted its time allowance')
                require(version['exit_code'] == 0 and version['stdout'].decode(errors='replace').strip() == self.config['expected_version'], 'STATUS_VERSION', 'Metadata CLI version changed')
                require(time.monotonic() < deadline, 'STATUS_TIMEOUT', 'Metadata allowance expired before server startup')
                process = subprocess.Popen([self.config['executable'],*STARTUP],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,cwd=directory,start_new_session=True)
            except (OSError,subprocess.TimeoutExpired):
                raise Mark2Error('STATUS_UNAVAILABLE','Supported CLI account metadata is unavailable',required_action='preserve the task checkpoint; inspect the pinned CLI without changing auth mode') from None
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout,selectors.EVENT_READ,'stdout')
                    selector.register(process.stderr,selectors.EVENT_READ,'stderr')
                    buffer = bytearray();total = 0;events = 0
                    def send(value):
                        try:process.stdin.write((canonical(value)+'\n').encode());process.stdin.flush()
                        except (OSError,BrokenPipeError):raise Mark2Error('STATUS_UNAVAILABLE','Metadata process stopped') from None
                    def receive(request_id):
                        nonlocal total,events
                        while True:
                            while b'\n' in buffer:
                                line,_,rest = buffer.partition(b'\n');buffer[:] = rest;events += 1
                                require(events <= 1000, 'STATUS_BOUND', 'Metadata event ceiling reached')
                                try:value = json.loads(line)
                                except (ValueError,RecursionError):raise Mark2Error('STATUS_PROTOCOL','Malformed account metadata response') from None
                                require(isinstance(value,dict), 'STATUS_PROTOCOL', 'Metadata response must be an object')
                                if 'method' in value and 'id' in value:
                                    raise Mark2Error('AUTH_INTERACTIVE_REQUIRED','Account metadata requires an unsupported external auth action',required_action='finish supported codex login interactively, then refresh metadata; no credentials are exported')
                                if type(value.get('id')) is int and value['id'] == request_id:
                                    require('error' not in value and isinstance(value.get('result'),dict), 'STATUS_UNAVAILABLE', 'Account metadata request failed; raw error details were discarded')
                                    return value['result']
                            remaining = deadline-time.monotonic()
                            require(remaining > 0 and selector.get_map(), 'STATUS_TIMEOUT', 'Account metadata read did not complete')
                            for key,_ in selector.select(min(remaining,0.1)):
                                data = os.read(key.fileobj.fileno(),4096)
                                if not data:selector.unregister(key.fileobj);continue
                                total += len(data)
                                require(total <= 262144, 'STATUS_BOUND', 'Account metadata output ceiling reached')
                                if key.data == 'stdout':buffer.extend(data)
                    send({'id':1,'method':'initialize','params':{'clientInfo':{'name':'mark2-coder','title':'Mark 2','version':'0.1.0'},'capabilities':{'experimentalApi':False,'explicitGatewayOauth':True}}})
                    receive(1);send({'method':'initialized','params':{}})
                    send({'id':2,'method':'account/read','params':{'refreshToken':bool(refresh)}});account = receive(2)
                    if _account_fingerprint(account.get('account'))['method'] != 'chatgpt':
                        return normalize(project_id,self.config,route,account,{},refresh=refresh,source_environment=env)
                    send({'id':3,'method':'account/rateLimits/read','params':{'excludeResetCreditDetails':True,'supportsLunaReserve':False}});quota = receive(3)
                    send({'id':4,'method':'account/read','params':{'refreshToken':False}});after = receive(4)
                    require(_account_fingerprint(account.get('account')) == _account_fingerprint(after.get('account')), 'AUTH_CHANGED', 'Account changed during the full metadata read')
                    return normalize(project_id,self.config,route,after,quota,refresh=refresh,source_environment=env)
            finally:
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                try:process.wait(timeout=1)
                except subprocess.TimeoutExpired:pass
                for stream in (process.stdin,process.stdout,process.stderr):
                    try:stream.close()
                    except OSError:pass


class MetadataProvider:
    """Account checks can qualify metadata without qualifying native inference."""
    name = 'codex_cli'
    def __init__(self, config):
        self._configuration = dict(config)
        transport_pin(self._configuration)
        self.model = config['model']
        self.reasoning_effort = config['reasoning_effort']
    def configuration(self):
        return dict(self._configuration)
    def observe(self, project_id, route, *, refresh=False):
        return CodexMetadataClient(self._configuration).observe(project_id, route, refresh=refresh)


def auth_source_context(environment):
    return digest({'home':environment.get('HOME'),'codex_home':environment.get('CODEX_HOME'),'startup':STARTUP})
