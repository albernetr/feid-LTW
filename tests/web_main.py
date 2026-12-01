"""What the simulated browser runs for each test: the web application of that test's installation, and the demos of the
design system."""
import importlib
import sys

for name in [m for m in sys.modules if m.startswith(('feid_quality.entrypoints.web.design_system.demos', 'feid_quality.bootstrap.web'))]:
    del sys.modules[name]
for demo in ('assistant', 'layouts'):
    importlib.import_module(f'feid_quality.entrypoints.web.design_system.demos.{demo}')
from nicegui import ui  # noqa: E402

from feid_quality.bootstrap import web  # noqa: E402
from feid_quality.bootstrap.installation import Installation  # noqa: E402
from feid_quality.platform.config.data_dir import feid_quality_data_dir  # noqa: E402

web.register(Installation(feid_quality_data_dir()))
ui.run(storage_secret='test', reload=False)
