"""Bounded AST evidence with a private, replaceable, source-keyed parser cache."""
from __future__ import annotations
import ast
import json
import hashlib
import sqlite3
import keyword
from pathlib import Path
import re
import sys
import time
from .contracts import validate
from .errors import Mark2Error,require
from .util import atomic_write,canonical,confined,digest

PARSER_SPEC={'version':'python-ast/v2','python':str(sys.version_info.major)+'.'+str(sys.version_info.minor),'encoding':'utf-8-strict','maximum_source_bytes':200000,'maximum_symbols':80,'maximum_name_characters':200,'traversal':'ast.walk-breadth-first'}
CACHE_LIMIT=2048
CACHE_BYTES=16000000
CACHE_ENTRY_BYTES=100000


class SymbolCache:
    def __init__(self,store):self.store=store

    def _path(self,key):return confined(self.store.root,'.mark2/cache/parsed-symbols/'+key+'.json',private=True)

    def get(self,key,source_hash,spec,source_bytes):
        try:
            path=self._path(key)
            if not path.is_file() or path.stat().st_size>CACHE_ENTRY_BYTES:return None
            with self.store.connect() as db:row=db.execute('SELECT value FROM metadata WHERE key=?',('parser-cache:'+key,)).fetchone()
            if not row:return None
            raw=path.read_bytes()
            if digest(raw)!=json.loads(row[0])['hash']:return None
            value=validate(json.loads(raw),'symbol-cache/v1')
            if value['source_hash']!=source_hash or value['parser_spec']!=spec or value['parser_spec_hash']!=digest(spec) or value['source_bytes']!=source_bytes:return None
            if any(not symbol['name'].isidentifier() or keyword.iskeyword(symbol['name']) for symbol in value['symbols']):return None
            if value['status']=='unparsed' and value['symbols']:return None
            try:path.touch()
            except OSError:pass
            return value
        except (OSError,ValueError,TypeError,KeyError,RecursionError,sqlite3.Error,Mark2Error):return None

    def put(self,key,value):
        try:
            path=self._path(key);path.parent.mkdir(parents=True,exist_ok=True);path.parent.chmod(0o700)
            raw=canonical(value).encode()
            if len(raw)>CACHE_ENTRY_BYTES:return False
            atomic_write(path,raw)
            with self.store.transaction() as db:db.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',('parser-cache:'+key,canonical({'hash':digest(raw)})))
            self._prune(path.parent)
            return True
        except (OSError,ValueError,TypeError,KeyError,RecursionError,sqlite3.Error,Mark2Error):return False

    def _prune(self,directory):
        files=[]
        for path in directory.iterdir():
            if not re.fullmatch(r'[a-f0-9]{64}\.json',path.name) or path.is_symlink() or not path.is_file():continue
            info=path.stat()
            if info.st_nlink!=1:continue
            files.append((info.st_mtime_ns,path,info.st_size))
        files.sort(key=lambda row:(row[0],row[1].name));total=sum(row[2] for row in files);count=len(files)
        for _,path,size in files:
            if count<=CACHE_LIMIT and total<=CACHE_BYTES:break
            path.unlink(missing_ok=True);count-=1;total-=size
            with self.store.transaction() as db:db.execute('DELETE FROM metadata WHERE key=?',('parser-cache:'+path.stem,))
        present=[path.stem for _,path,_ in files if path.exists() and not path.is_symlink() and path.is_file() and path.stat().st_nlink==1]
        with self.store.transaction() as db:
            db.execute("DELETE FROM metadata WHERE key LIKE 'parser-cache:%' AND key NOT IN (SELECT 'parser-cache:' || value FROM json_each(?))",(canonical(present),))


def extract(raw,source_hash,spec,stats):
    stats['parser_invocations']+=1
    symbols=[];omitted=0;status='parsed'
    try:
        tree=ast.parse(raw.decode('utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):continue
            if len(symbols)>=spec['maximum_symbols'] or len(node.name)>spec['maximum_name_characters']:omitted+=1;continue
            symbols.append({'name':node.name,'line':node.lineno,'kind':type(node).__name__})
    except (SyntaxError,UnicodeError,ValueError,RecursionError,MemoryError):status='unparsed';symbols=[];omitted=0
    value={'schema':'symbol-cache/v1','source_hash':source_hash,'source_bytes':len(raw),'parser_spec':spec,'parser_spec_hash':digest(spec),'status':status,'symbols':symbols,'omitted_symbols':omitted}
    return validate(value,'symbol-cache/v1')


def source_symbols(root,name,metadata,cache,stats):
    spec=dict(PARSER_SPEC);path=confined(root,name)
    try:
        require(path.is_file(),'MAP_SOURCE_CHANGED','Selected map source disappeared')
        if path.stat().st_size>spec['maximum_source_bytes']:
            hasher=hashlib.sha256();size=0
            with path.open('rb') as stream:
                for chunk in iter(lambda:stream.read(65536),b''):
                    size+=len(chunk)
                    require(size<=256000000,'MAP_SOURCE_CHANGED','Selected source grew beyond the authoritative inventory bound')
                    hasher.update(chunk)
            require('sha256:'+hasher.hexdigest()==metadata['hash'],'MAP_SOURCE_CHANGED','Oversized selected input differs from its observed identity')
            stats['selected_python_bytes']+=size;stats['selected_source_reads']+=1
            return {'symbols_status':'source_over_parser_bound'}
        raw=path.read_bytes()
    except OSError:raise Mark2Error('MAP_SOURCE_CHANGED','Selected map source changed during preprocessing') from None
    require(len(raw)<=spec['maximum_source_bytes'] and digest(raw)==metadata['hash'],'MAP_SOURCE_CHANGED','Selected symbol bytes differ from their observed source hash')
    stats['selected_python_bytes']+=len(raw);stats['selected_source_reads']+=1
    key=digest({'source_hash':metadata['hash'],'parser_spec':spec})[7:]
    value=cache.get(key,metadata['hash'],spec,len(raw)) if cache else None
    if value is not None:stats['parser_cache_hits']+=1
    else:
        if cache:stats['parser_cache_misses']+=1
        value=extract(raw,metadata['hash'],spec,stats)
        if cache and cache.put(key,value):stats['parser_cache_writes']+=1
    return {'symbols':value['symbols'],'symbols_status':value['status'],'omitted_symbols':value['omitted_symbols']}


def repository_map(root,*,max_files=200,max_characters=12000,deny_paths=(),query='',relevant_paths=(),observed=None,allowed_paths=None,store=None,use_cache=True,expected_policy_hash=None):
    from .project import inventory,root_path
    from .policy import denied,restrictions
    from .util import relative
    started=time.monotonic();root=root_path(root)
    require(type(max_files) is int and 0<=max_files<=1000 and type(max_characters) is int and 0<=max_characters<=48000,'MAP_BOUND','Map limits exceed bounded navigation scope')
    require(isinstance(query,str) and len(query)<=4000 and len(relevant_paths)<=128,'MAP_BOUND','Query/path hints exceed bounded navigation scope')
    require(type(use_cache) is bool,'MAP_BOUND','Cache selection must be explicit Boolean metadata')
    restrictions_now=list(deny_paths)
    if store is not None:
        require(store.root==root,'MAP_PROJECT','Parser cache belongs to another project root')
        restrictions_now+=restrictions(store,expected_hash=expected_policy_hash)['deny_paths']
    elif (root/'.mark2/policies.json').exists() or (root/'.mark2/policies.json').is_symlink():
        from types import SimpleNamespace
        restrictions_now+=restrictions(SimpleNamespace(root=root),expected_hash=expected_policy_hash)['deny_paths']
    policy={'deny_paths':restrictions_now}
    hints=[]
    for path in relevant_paths:
        relative(path)
        if not denied(path,policy):hints.append(path)
    tokens=set(re.findall(r'[a-z_][a-z0-9_]{1,63}',query.lower()))
    all_files=inventory(root) if observed is None else observed
    visible={name:value for name,value in all_files.items() if not denied(name,policy) and (allowed_paths is None or name in allowed_paths)}
    files={name:value for name,value in visible.items() if 'hash' in value and 'symlink' not in value}
    parents={str(Path(path).parent) for path in hints}
    def ranking(name):
        exact=any(name==hint or name.startswith(hint+'/') for hint in hints)
        words=set(re.findall(r'[a-z_][a-z0-9_]{1,63}',name.lower())) | set(re.split(r'[^a-z0-9]+',name.lower()));score=len(words & tokens)
        neighbor=str(Path(name).parent) in parents
        return (0 if exact else 1 if score else 2 if neighbor else 3,-score,name)
    stats={'parser_cache_hits':0,'parser_cache_misses':0,'parser_cache_writes':0,'parser_invocations':0,'selected_python_bytes':0,'selected_source_reads':0,'inventory_reused':observed is not None,'cache_enabled':store is not None and use_cache,'candidates_examined':0}
    cache=SymbolCache(store) if store is not None and use_cache else None
    rows=[];size=0;unsupported_selected=0
    candidates=sorted(files,key=ranking) if max_files and max_characters else []
    for name in candidates:
        if len(rows)>=max_files or size>=max_characters or stats['candidates_examined']>=max(32,max_files*4):break
        stats['candidates_examined']+=1
        try:confined(root,name)
        except Mark2Error as error:
            if allowed_paths is not None:raise
            if error.code not in {'SYMLINK_PATH','HARDLINK_PATH','PROTECTED_PATH','SPECIAL_FILE'}:raise
            unsupported_selected+=1
            continue
        metadata=files[name];row={'path':name,'identity':metadata}
        if size+len(canonical(row))>max_characters:continue
        if name.endswith('.py') and 'hash' in metadata:row.update(source_symbols(root,name,metadata,cache,stats))
        encoded=canonical(row)
        if size+len(encoded)>max_characters and 'symbols' in row:
            row={'path':name,'identity':metadata,'symbols_status':'symbol_detail_exceeds_map_budget','omitted_symbols':len(row['symbols'])+row.get('omitted_symbols',0)}
            encoded=canonical(row)
        if size+len(encoded)>max_characters:continue
        rows.append(row);size+=len(encoded)
    source_hash=digest(visible)
    stats['elapsed_seconds']=max(0,time.monotonic()-started)
    return {'parser_version':PARSER_SPEC['version'],'parser_spec_hash':digest(PARSER_SPEC),'source_hash':source_hash,'entries':rows,'omitted_files':len(visible)-len(rows),'unsupported_inputs_omitted':len(visible)-len(files)+unsupported_selected,
            'selection_version':'task-path/v1','selection_hash':digest({'selection_version':'task-path/v1','query':query,'relevant_paths':hints,'max_files':max_files,'max_characters':max_characters,'candidate_source_hash':source_hash}),
            'relevant_paths_requested':len(hints),'relevant_paths_selected':sum(any(row['path']==hint or row['path'].startswith(hint+'/') for row in rows) for hint in hints),
            'entry_characters':size,'coverage':'Bounded policy-permitted advisory navigation; unsupported identities are omitted. Omissions do not remove required inputs or prove behavioral coverage',
            'selection_policy':'explicit paths, query/path-token overlap, parent neighbors, lexical fallback; denied sources filtered before cache access',
            'executed_project_code':False,'cache_metrics':stats}
