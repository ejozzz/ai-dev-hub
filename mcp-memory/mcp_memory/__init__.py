"""Private offline memory. Local model assets never fall back to the Hub."""
import os

os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'

__version__ = "0.2.0"
