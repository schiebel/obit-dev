Obit Pixi Build
===============

A `pixi <https://pixi.sh/>`_ build environment for
`Obit astronomy software <https://github.com/bill-cotton/Obit>`_ (Bill Cotton, NRAO).

It builds Obit, its ~100 tasks (including ``WVRCal`` with the ALMA WVR
library), the ObitTalk Python interface and the ObitView image display into
this directory, without installing anything system-wide.

Supports **Linux x86-64**, **macOS Intel (x86-64)** and **macOS Apple Silicon (arm64)**.

.. contents::
   :local:
   :depth: 1

----

Prerequisites
-------------

**1. Apple developer tools** *(macOS only)*

The Command Line Tools are enough; full Xcode.app is not needed::

    xcode-select --install

If both Xcode.app and the Command Line Tools are installed, make sure the
selected one is the one you mean to use (see `Troubleshooting`_)::

    xcode-select -p

**2. XQuartz** *(macOS only)*

Needed to build OpenMotif (for ObitView) and to display ObitView. Install it
from https://www.xquartz.org/, then **log out and back in**.

**3. Pixi**

::

    curl -fsSL https://pixi.sh/install.sh | bash

Restart your shell so ``pixi`` is on your ``PATH``, then check with
``pixi --version``.

Everything else (Python, CFITSIO, FFTW, GSL, GLib, curl, zlib, PLplot,
Boost headers, X11 runtime libraries) comes from conda-forge, and SWIG,
xmlrpc-c, OpenMotif and the ALMA WVR libraries are built from source by the
build scripts. You do **not** need Homebrew, MacPorts, AIPS or LaTeX.

----

Quick start
-----------

Start from a fresh clone. Obit's own source is not part of this repository;
the first build step clones it from GitHub into ``src/Obit/``.

::

    git clone https://github.com/schiebel/obit-dev
    cd obit-dev

    pixi run -e osx-arm build-all       # Apple Silicon
    pixi run -e osx-arm write-setup
    pixi run -e osx-arm test

Use ``-e osx-intel`` on an Intel Mac and ``-e linux-dev`` on Linux.

A first build takes 10-30 minutes depending on the machine. Then, in each
new shell::

    source setup.sh        # bash / zsh
    source setup.csh       # csh / tcsh

and run ``ObitTalk``, ``ObitTalk3``, ``ObitView``, or Python with
``import Obit``.

.. note::

   csh/tcsh users: the ``pixi run bash -c "..."`` style used in some
   examples relies on bash quoting. Use ``source setup.csh`` and run the
   tools directly instead.

----

Build tasks
-----------

Each task declares its dependencies in ``pixi.toml``, and pixi runs any
upstream tasks first. For example, ``pixi run build-obitview`` also runs
``clone-repo``, ``build-swig``, ``build-xmlrpc``, ``build-wvr``,
``build-obit`` and ``build-motif``.

.. list-table::
   :header-rows: 1
   :widths: 24 30 46

   * - Command
     - Also runs
     - What it does
   * - ``clone-repo``
     - —
     - Clones (or updates) ``github.com/bill-cotton/Obit`` into ``src/Obit/``
   * - ``build-swig``
     - ``clone-repo``
     - SWIG 3.0.12 from source into ``tmp/swig-install/``
   * - ``build-xmlrpc``
     - ``clone-repo``
     - Obit's bundled xmlrpc-c into ``tmp/xmlrpc-install/``
   * - ``build-wvr``
     - ``clone-repo``
     - ALMA WVR libraries (bnmin1 + libair) from Obit's bundled tarballs
       into ``tmp/wvr-install/``, for ``WVRCal``
   * - ``build-motif``
     - ``clone-repo``
     - OpenMotif 2.3.8 into ``tmp/motif-install/``
   * - ``build-obit``
     - ``clone-repo``, ``build-swig``, ``build-xmlrpc``, ``build-wvr``
     - Obit C library, Python bindings and all task executables
   * - ``build-obitview``
     - ``build-obit``, ``build-motif``
     - ObitView image display
   * - ``build-obittalk``
     - ``build-obit``
     - ObitTalk / ObitTalk3 Python interface
   * - ``build-all``
     - everything above
     - The full build
   * - ``build-core``
     - ``clone-repo``, ``build-swig``, ``build-xmlrpc``, ``build-wvr``, ``build-obit``
     - Obit library and tasks only: no ObitView, no ObitTalk
   * - ``write-setup``
     - —
     - Writes ``setup.sh`` / ``setup.csh`` (``OBIT``, ``PYTHONPATH``,
       ``PATH`` and library paths)
   * - ``vendor-tarballs``
     - —
     - Copies the SWIG and OpenMotif downloads into ``vendor/`` and
       writes ``vendor/SHA256SUMS`` (see `Vendored sources`_)
   * - ``test``
     - —
     - Smoke tests of the finished build (see `Testing the build`_)
   * - ``test-viewer``
     - —
     - ``test`` plus a live ObitView display test (needs a display)
   * - ``clean``
     - —
     - Removes build artefacts; keeps the cloned source and downloads
   * - ``clean-all``
     - —
     - Removes ``src/`` and ``tmp/`` entirely

----

Testing the build
-----------------

::

    pixi run -e osx-arm test           # about 10 seconds
    pixi run -e osx-arm test-viewer    # also opens ObitView briefly

The tests need no AIPS installation, network access or data of your own,
and they work in a temporary directory. Each line covers a piece of the
build that has broken in the past:

.. list-table::
   :header-rows: 1
   :widths: 16 84

   * - Check
     - What it verifies
   * - ``python``
     - The Obit Python bindings import (``libObit`` is found at run time)
   * - ``tasks``
     - Every ``tasks/*.c`` has an executable in ``$OBIT/bin``; missing ones are named
   * - ``task-run``
     - A task (SubImage) runs through ObitTalk's ``ObitTask.go()`` and writes output
   * - ``aips-io``
     - An image is copied from FITS to a temporary AIPS disk and read back
   * - ``rpc-client``
     - Obit's XML-RPC client can talk to a stand-in ObitView
       (guards against the "Display unavailable" problem)
   * - ``wvr``
     - The ALMA WVR library returns sensible phase-correction coefficients
   * - ``wvrcal``
     - ``WVRCal`` is linked against the WVR library and its libraries resolve
   * - ``obittalk``
     - ``ObitTalk`` and ``ObitTalk3`` start and exit cleanly
   * - ``obitview``
     - ObitView exists and its shared libraries resolve
   * - ``viewer``
     - (``test-viewer`` only) ObitView starts and displays an image over XML-RPC

A successful ``test-viewer`` run ends with ``10 passed, 0 failed, 0 skipped``
(plain ``test`` skips the ``viewer`` check). On failure the exit status is
1, the message usually names the fix, and the scratch directory is kept for
inspection. When reporting a problem, please include this output.

The test script is ``test/run_tests.py``; after ``source setup.sh`` it can
also be run directly (``python test/run_tests.py -v`` shows task output).

----

Using Obit
----------

**ObitTalk and Python 3.** ObitTalk, ObitTalk3 and the Obit Python modules
all run on the pixi environment's Python 3 (3.8-3.11). Python 2 is not
needed, and ``ObitTalk`` and ``ObitTalk3`` start the same interpreter.
Older pipeline scripts written for Python 2 (for example ``print x``
without parentheses) need converting. The environment includes ``2to3``::

    source setup.sh
    2to3 -w my_pipeline.py      # converts in place, keeps my_pipeline.py.bak

**Tasks.** Tasks run from ObitTalk as ``$OBIT/bin/<Task>`` with their
parameter definitions in ``$OBIT/TDF/``. ``setup.sh`` sets ``OBIT``.

**AIPS data.** Obit reads and writes AIPS data directly, and **AIPS does not
need to be installed**: point Obit at an existing AIPS data directory
(``DA01`` etc.). In ObitView, *File → Open AIPS*: set the AIPS user number,
type the full directory path, press **Return** to list the catalog, select
an image, then **Open**.

**ObitView.** On macOS, XQuartz must be running. ObitView listens for
ObitTalk on port 8765. Warnings like this at start-up are harmless::

    Warning:
        Name: Options
        Class: XmCascadeButton
        Illegal mnemonic character;  Could not convert X KEYSYM to a keycode

----

Troubleshooting
---------------

**"tapi error: malformed file ... unknown architecture" or "C compiler
cannot create executables" (macOS).** The compiler, linker and SDK are
coming from different Apple installs (e.g. Xcode.app's linker with a newer
Command Line Tools SDK). The build scripts always take all three from the
install chosen by ``xcode-select``, and check this at the start of each
step. If that check fails, pick one install::

    xcode-select -p
    xcrun --show-sdk-path
    ls /Library/Developer/CommandLineTools/SDKs/
    sudo xcode-select -s /Library/Developer/CommandLineTools   # or /Applications/Xcode.app

Also check that ``SDKROOT`` is not set in your shell start-up files.

**MacPorts or Homebrew on the PATH.** The build does not need them, and
their compilers and libraries can be picked up by configure scripts. If a
build step fails oddly, try it with a plain ``PATH``::

    env PATH=/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.pixi/bin pixi run -e osx-arm build-all

**Rebuilding after an update.** After ``git pull``, rebuild with
``pixi run -e osx-arm build-all`` and run ``test``. If anything looks
stale, run ``pixi run clean`` (or ``clean-all``) first.

**Forcing a compiler or SDK.** ``OBIT_CC``, ``OBIT_CXX`` and
``OBIT_SDKROOT`` override the automatic choice (see
``build-scripts/toolchain.sh``). Normally they are not needed.

----

How it works
------------

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Script
     - What it does
   * - ``toolchain.sh``
     - Sourced by every build script. Chooses one consistent C/C++
       compiler, linker and SDK (on macOS via ``xcrun`` from the
       ``xcode-select`` install; on Linux the conda-forge compilers),
       then proves it can compile and link a C and a C++ program.
   * - ``common-env.sh``
     - Shared compiler/linker flags, library paths and configure options.
   * - ``clone-repo.sh``
     - Clones or updates Obit in ``src/Obit/``.
   * - ``build-swig.sh``
     - Builds SWIG 3.0.12, which Obit's interface files require.
   * - ``build-xmlrpc.sh``
     - Builds xmlrpc-c 1.06 from Obit's tarball with ``-fPIC``. Patches it
       for modern compilers: C23 ``bool`` keywords, ``-std=gnu11``, and
       ``long`` arguments to ``curl_easy_setopt()`` (on Apple arm64 the
       old ``int`` arguments made every ObitTalk → ObitView call fail).
   * - ``build-wvr.sh``
     - Builds bnmin1 1.11 and libair 1.0.1 (the "almawvr" library) from
       Obit's tarballs, with tests disabled so only Boost headers are
       needed. Patches the 2010-era C++ for current GCC and clang/libc++.
   * - ``build-motif.sh``
     - Builds OpenMotif 2.3.8 against conda's X11 libraries (on macOS
       using XQuartz headers).
   * - ``build-obit.sh``
     - Configures Obit (with WVR), builds the C library and Python
       bindings, creates ``libObit.so`` (Obit plus xmlrpc-c objects,
       needed for ``import _Obit``), then builds every task and reports
       any that failed.
   * - ``build-obitview.sh``
     - Builds ObitView against the from-source Motif and Obit, and runs
       ``patch-obitview-aipsbox.py`` to fix the *Open AIPS* dialog
       (crash on reopening, placeholder text in the directory field).
   * - ``build-obittalk.sh``
     - Builds and installs ObitTalk into ``src/Obit/opt/``, fixing its
       launcher scripts to use the pixi Python and a Python 3 issue in
       ``ObitTalk.py``.
   * - ``write-setup.sh``
     - Writes ``setup.sh`` and ``setup.csh``.

Dependencies:

.. list-table::
   :header-rows: 1
   :widths: 16 36 48

   * - Library
     - Source
     - Notes
   * - CFITSIO, FFTW 3, GSL, GLib, curl, zlib, PLplot
     - conda-forge
     -
   * - Python
     - conda-forge
     - 3.8-3.11, to match Obit's SWIG bindings
   * - Boost
     - conda-forge ``boost-cpp``
     - headers only, for the WVR libraries
   * - SWIG
     - built from source (3.0.12)
     - Obit's bindings require SWIG 3.x
   * - xmlrpc-c
     - built from Obit's bundled source (1.06.18)
     - patched for modern compilers
   * - OpenMotif
     - built from source (2.3.8)
     - not on conda-forge for macOS
   * - bnmin1, libair
     - built from Obit's bundled sources
     - ALMA WVR support for ``WVRCal``

Vendored sources
~~~~~~~~~~~~~~~~

SWIG and OpenMotif are the only sources downloaded from outside GitHub and
conda-forge (from SourceForge). Copies are kept in ``vendor/`` so the build
does not depend on SourceForge being reachable. ``build-scripts/get-tarball.sh``
looks for each tarball in ``vendor/``, then in the ``tmp/`` download cache,
and only then downloads it. Each copy is checked against
``vendor/SHA256SUMS``, and the build stops if a checksum doesn't match.
To refresh the copies after changing a version::

    pixi run vendor-tarballs
    git add vendor && git commit

The xmlrpc-c, bnmin1 and libair tarballs come from Obit's own repository
(``src/Obit/other/tarballs``).

To see installed conda-forge versions use ``pixi list`` (e.g.
``pixi list | grep -E "cfitsio|fftw|gsl|python"``). The Obit revision is
in ``src/Obit/ObitSystem/Obit/src/ObitVersion.c``.

Platform notes:

- **macOS:** XQuartz supplies the X11 headers that conda-forge's xorg
  packages omit; run-time linking uses conda's X11 libraries. Motif and
  Obit are compiled with older C standards (``-std=gnu11``,
  ``-std=gnu89``) because both codebases predate modern C rules.
- **Linux:** OpenMotif is built from source too, for consistency, and
  XQuartz is not needed. Everything is compiled with ``-fPIC``.
