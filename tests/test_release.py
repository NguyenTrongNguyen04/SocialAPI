from fastapi.testclient import TestClient
from app.main import create_app

def test_health_identifies_release_without_secrets(tmp_path):
    with TestClient(create_app(api_key='private-test-key',data_dir=str(tmp_path),start_worker=False)) as client:
        response=client.get('/health')
        assert response.json()=={'ok':True,'release':'2026.12.24.1'}
        assert client.get('/health/ready').json()['ok'] is True
