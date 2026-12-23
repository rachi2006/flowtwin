#!/usr/bin/env python3
"""
FlowTwin — AI-Powered Digital Twin for Small Businesses
Application entry point.
"""

import os
from app import create_app

# Get configuration from environment
config_name = os.environ.get('FLASK_ENV', 'development')

app = create_app(config_name)


if __name__ == '__main__':
    if app.config['PRODUCTION']:
        raise RuntimeError(
            'The built-in Flask server is development-only; use a production WSGI server.'
        )
    # Run the Flask development server
    port = int(os.environ.get('PORT', 5000))
    debug = app.config['DEBUG']
    app.run(host='0.0.0.0', port=port, debug=debug)