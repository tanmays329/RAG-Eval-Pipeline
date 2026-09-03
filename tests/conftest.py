"""
Explicitly loads .env into the environment before pytest collects any test
modules. This is needed because `deepeval test run` doesn't reliably
auto-load .env on all platforms/versions -- without this, LOCAL_MODEL_NAME
and friends never make it into os.environ before DeepEval's metrics classes
are instantiated at collection time.
"""

from dotenv import load_dotenv

load_dotenv()
