"""Lane admission fails visibly instead of silently skipping release coverage."""
import pytest
from .conftest import lane_prerequisite,pytest_collection_modifyitems

def test_offline_needs_no_environment(monkeypatch):
 monkeypatch.delenv('MARK2_DOCKER_IMAGE',raising=False)
 monkeypatch.delenv('MARK2_TRANSPORT_BUNDLE',raising=False)
 assert lane_prerequisite('offline') is None
 assert 'digest-pinned' in lane_prerequisite('docker')
 assert 'explicit authority' in lane_prerequisite('live_provider')

def test_missing_image_and_daemon_are_distinct(monkeypatch):
 from types import SimpleNamespace
 monkeypatch.setenv('MARK2_DOCKER_IMAGE','python@sha256:'+'a'*64)
 monkeypatch.setattr('subprocess.run',lambda *a,**k:SimpleNamespace(returncode=1))
 assert 'daemon' in lane_prerequisite('docker')
 monkeypatch.setattr('subprocess.run',lambda argv,**k:SimpleNamespace(returncode=0 if argv[1]=='info' else 1))
 assert 'missing' in lane_prerequisite('docker')

def test_selected_empty_lane_is_error():
 class Config:
  def getoption(self,key):return 'docker'
 with pytest.raises(pytest.UsageError,match='zero selected'):
  pytest_collection_modifyitems(Config(),[])
