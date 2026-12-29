import sys

if "--child" in sys.argv:
    from .app import main

    main()
elif "--background" in sys.argv or "--stop" in sys.argv:
    from .running import main as command

    sys.exit(command())
else:
    from .starter import main as start

    sys.exit(start())
