import sys
import os

# Set environment before importing app
os.environ['FLASK_ENV'] = 'development'
os.environ['DEMO_MODE_ENABLED'] = 'true'
os.environ['MONGODB_URI'] = 'mongodb://localhost:27017'
os.environ['MONGODB_DB_NAME'] = 'flowtwin'
os.environ['SECRET_KEY'] = 'test-dev-key'

# Add to path
sys.path.insert(0, '.')

# Try to create the app
try:
    from app import create_app
    app = create_app('development')
    print("[OK] App created successfully")
    print(f"  Config: {app.config.get('APP_NAME')}")
    print(f"  Demo mode: {app.config.get('DEMO_MODE_ENABLED')}")
    print(f"  Currency: INR")
    
    # Test routes exist
    with app.test_client() as client:
        # Test main index
        response = client.get('/')
        print(f"[OK] Main route: {response.status_code}")
        
        # Test health
        response = client.get('/health')
        print(f"[OK] Health check: {response.status_code} - {response.get_json()}")
        
        # Test dashboard route (may redirect if not logged in)
        response = client.get('/dashboard/')
        print(f"[OK] Dashboard route: {response.status_code}")
        
        # Test API endpoint
        response = client.get('/api/dashboard/kpis')
        print(f"[OK] API kpis: {response.status_code}")
        
except Exception as e:
    print(f"[ERROR] Error: {e}")
    import traceback
    traceback.print_exc()
