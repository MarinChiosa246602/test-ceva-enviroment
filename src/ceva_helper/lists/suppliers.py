# Empty in this package: fill it with uv run ceva-import-suppliers (see below).
"""CEVA's supplier list: supplier number -> the supplier name as TOPdesk uses it.

The helper reads a supplier number from the email (the Seller ID line for LVB, with '-r'
added, or the Leverancier line for Own). TOPdesk stores the supplier as a name, so the helper
looks the number up here and shows the name an agent would pick.

This file is made by a command, from CEVA's supplier list file (xlsx or csv). In PowerShell, in
the code folder:

    uv run ceva-import-suppliers "<path to the supplier xlsx or csv>"

Run it again after every new supplier list: it writes this whole file again, so changes made
by hand are lost. While SUPPLIERS is empty, the helper reads the supplier list file instead
(see src/ceva_helper/lists/supplier_names.py).

This list is CEVA data. Keep it on CEVA's laptops and never put it in a public place, such as
a public code repository or a shared folder outside CEVA.
"""

SUPPLIERS = {}
