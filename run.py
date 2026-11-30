import os
import sys

from sluci import config, db
from sluci.api import create_app
from sluci.seed import seed

if __name__ == "__main__":
    if "--reset" in sys.argv or not os.path.exists(config.DB_PATH):
        seed(reset=True)
        print("Seeded synthetic data into", config.DATA_DIR)
    app = create_app()
    port = int(os.environ.get("PORT", "5000"))
    print("SL-UCI prototype %s on http://127.0.0.1:%d  (demo mode %s, synthetic data only)" % (config.VERSION, port, config.DEMO_MODE))
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, threaded=True)
