"""Build the installable Roblox plugin file from source.lua.

    python plugin/build.py

Writes plugin/SubAnimations.rbxmx. The .rbxmx is a plain Roblox model file, so
you can also drag it straight into Studio or drop it in the Plugins folder.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source.lua"
TARGET = HERE / "SubAnimations.rbxmx"

TEMPLATE = """<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" \
xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" \
xsi:noNamespaceSchemaLocation="http://www.roblox.com/roblox.xsd" version="4">
\t<Item class="Script" referent="RBX0">
\t\t<Properties>
\t\t\t<string name="Name">SubAnimations</string>
\t\t\t<ProtectedString name="Source"><![CDATA[{source}]]></ProtectedString>
\t\t</Properties>
\t</Item>
</roblox>
"""


def main() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    if "]]>" in source:
        raise SystemExit("source.lua must not contain the CDATA terminator ]]>")
    TARGET.write_text(TEMPLATE.format(source=source), encoding="utf-8")
    print(f"wrote {TARGET} ({TARGET.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
