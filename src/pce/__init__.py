"""Price change explainer (Scenario 1).

Reads the legacy SAP export files and the company's Excel price lists, compares this
year's costed BOM with last year's frozen BOM, and explains each change from the
remarks the item manager recorded. Nothing here talks to the SAP database.
"""

__version__ = "1.0.0"
