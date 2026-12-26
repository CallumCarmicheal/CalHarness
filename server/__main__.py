import sys

if "--child" in sys.argv:
    from .app import main

    main()
else:
    from .starter import main as start

    sys.exit(start())
