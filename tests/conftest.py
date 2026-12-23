"""Load the parts that need no Home Assistant, without the integration itself."""

from pathlib import Path
import sys
import types

package = types.ModuleType("vivab")
package.__path__ = [str(Path(__file__).parent.parent / "custom_components" / "vivab")]
sys.modules.setdefault("vivab", package)
