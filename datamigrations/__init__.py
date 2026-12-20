import sys
# Name der Migration ist Pflicht; weitere Argumente (z. B. --write) wertet die Migration selbst aus
if len(sys.argv) < 2:
    print("""
        Usage:
            python -m datamigrations <migration> [Optionen der Migration]
        Example:
            python -m datamigrations add_observatory_reservations
            python -m datamigrations objectlist.import_objectlist --write
        """)
    exit(1)