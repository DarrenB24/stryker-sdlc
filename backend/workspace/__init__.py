from pathlib import Path
from dotenv import load_dotenv

# Both the API and worker load the same local configuration before importing services.
load_dotenv(Path(__file__).resolve().parents[2]/'.env',override=False)
