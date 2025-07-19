#!/usr/bin/env python
"""Run the Flask application."""
import os
from app import create_app

if __name__ == "__main__":
    app = create_app()
    
    # Get port from environment or default to 5000
    port = int(os.environ.get("PORT", 5000))
    
    # Run the app
    app.run(
        host="0.0.0.0",
        port=port,
        debug=app.config.get("DEBUG", False)
    )