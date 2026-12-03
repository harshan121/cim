#!/usr/bin/env bash
# V2.4 MacBook toolchain for the 64 x 64 full-array runs (scripts/v24/full64.py).
# Mirrors docs/spice_env.md (Linux): ngspice 47 with OSDI, IHP-Open-PDK e73adb4, PSP103 compiled with
# OpenVAF-reloaded. Everything goes to ~/eda; nothing needs sudo except Homebrew itself.
# OpenVAF-reloaded publishes no macOS binary, so it is built from source (Rust + Homebrew LLVM 18).
#
#   bash scripts/v24/setup_macos.sh            # all steps (idempotent: finished steps are skipped)
#   bash scripts/v24/setup_macos.sh check      # only report what is installed
set -euo pipefail

EDA="$HOME/eda"
NGSPICE_VER=47
PDK_COMMIT=e73adb4045731ddec21634146d536380057f6a26
OPENVAF_COMMIT=master        # Linux used the binary 20260616-3-g0e83f1ed; equivalence is checked by the smoke test
PDK_ROOT="$EDA/IHP-Open-PDK"
OSDI="$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/osdi"
NCPU=$(sysctl -n hw.ncpu)
REPO="$(cd "$(dirname "$0")/../.." && pwd)"

check() {
  echo "macOS $(sw_vers -productVersion) $(uname -m), $NCPU cores, $(( $(sysctl -n hw.memsize) / 1073741824 )) GB RAM"
  for f in "$EDA/ngspice/bin/ngspice" "$EDA/openvaf/openvaf-r" "$OSDI/psp103.osdi" "$OSDI/psp103_nqs.osdi" \
           "$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/models/cornerMOSlv.lib" "$EDA/venv/bin/python"; do
    [ -e "$f" ] && echo "  ok      $f" || echo "  MISSING $f"
  done
  [ -d "$PDK_ROOT/.git" ] && echo "  PDK at $(git -C "$PDK_ROOT" rev-parse --short HEAD) (want ${PDK_COMMIT:0:7})"
  [ -x "$EDA/ngspice/bin/ngspice" ] && "$EDA/ngspice/bin/ngspice" -v | grep -i "ngspice-" | head -1
}
[ "${1:-}" = "check" ] && { check; exit 0; }

# 0. Xcode command-line tools + Homebrew packages
xcode-select -p >/dev/null 2>&1 || { xcode-select --install; echo "re-run after the Xcode CLT install"; exit 1; }
command -v brew >/dev/null || { echo "install Homebrew first: https://brew.sh"; exit 1; }
brew install python@3.12 llvm@18 git curl
mkdir -p "$EDA/src"

# 1. Python environment (numpy, matplotlib)
if [ ! -x "$EDA/venv/bin/python" ]; then
  "$(brew --prefix python@3.12)/bin/python3.12" -m venv "$EDA/venv"
  "$EDA/venv/bin/pip" install --upgrade pip numpy matplotlib
fi

# 2. ngspice 47 from the official source release (OSDI on, X11 / readline off, as on Linux).
#    KLU is built in by default. OpenMP is left off: every run uses OMP_NUM_THREADS=1 (CIM_OMP_THREADS overrides).
if [ ! -x "$EDA/ngspice/bin/ngspice" ]; then
  cd "$EDA/src"
  [ -f ngspice-$NGSPICE_VER.tar.gz ] || curl -L -o ngspice-$NGSPICE_VER.tar.gz \
    "https://sourceforge.net/projects/ngspice/files/ng-spice-rework/$NGSPICE_VER/ngspice-$NGSPICE_VER.tar.gz/download"
  rm -rf ngspice-$NGSPICE_VER && tar xzf ngspice-$NGSPICE_VER.tar.gz
  cd ngspice-$NGSPICE_VER && mkdir -p release && cd release
  ../configure --prefix="$EDA/ngspice" --with-x=no --with-readline=no --enable-osdi --disable-debug \
    CFLAGS="-O2" CXXFLAGS="-O2"
  make -j"$NCPU" && make install
fi

# 3. IHP-Open-PDK, pinned to the commit used for every V2.x result (sparse: ngspice + verilog-a only)
if [ ! -d "$PDK_ROOT/.git" ]; then
  cd "$EDA"
  git clone --filter=blob:none --sparse https://github.com/IHP-GmbH/IHP-Open-PDK.git
  git -C "$PDK_ROOT" sparse-checkout set ihp-sg13g2/libs.tech/ngspice ihp-sg13g2/libs.tech/verilog-a
fi
git -C "$PDK_ROOT" fetch --quiet origin "$PDK_COMMIT" 2>/dev/null || true
git -C "$PDK_ROOT" checkout --quiet "$PDK_COMMIT"

# 4. OpenVAF-reloaded from source (Rust + LLVM 18 from Homebrew)
if [ ! -x "$EDA/openvaf/openvaf-r" ]; then
  command -v cargo >/dev/null || { curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y; }
  source "$HOME/.cargo/env"
  export LLVM_SYS_181_PREFIX="$(brew --prefix llvm@18)" PATH="$(brew --prefix llvm@18)/bin:$PATH"
  cd "$EDA/src"
  [ -d OpenVAF ] || git clone https://github.com/OpenVAF-Reloaded/OpenVAF.git
  cd OpenVAF && git checkout --quiet "$OPENVAF_COMMIT"
  ./configure --llvm=18 && ./build.sh --release
  mkdir -p "$EDA/openvaf"
  cp "$(find target/release -maxdepth 1 -type f -perm -u+x -name 'openvaf*' | head -1)" "$EDA/openvaf/openvaf-r"
fi

# 5. Compile the PDK Verilog-A models for this machine (same commands as docs/spice_env.md)
mkdir -p "$OSDI"
VA="$PDK_ROOT/ihp-sg13g2/libs.tech/verilog-a"
[ -f "$OSDI/psp103.osdi" ]     || (cd "$VA/psp103" && "$EDA/openvaf/openvaf-r" psp103.va     --output "$OSDI/psp103.osdi")
[ -f "$OSDI/psp103_nqs.osdi" ] || (cd "$VA/psp103" && "$EDA/openvaf/openvaf-r" psp103_nqs.va --output "$OSDI/psp103_nqs.osdi")
[ -f "$OSDI/r3_cmc.osdi" ]     || (cd "$VA/r3_cmc" && "$EDA/openvaf/openvaf-r" r3_cmc.va     --output "$OSDI/r3_cmc.osdi")
[ -f "$OSDI/mosvar.osdi" ]     || (cd "$VA/mosvar" && "$EDA/openvaf/openvaf-r" mosvar.va     --output "$OSDI/mosvar.osdi")

check
cat <<EOF

Environment for the runs (add to ~/.zshrc):
  export CIM_NGSPICE=$EDA/ngspice/bin/ngspice PDK_ROOT=$PDK_ROOT
  export PATH=$EDA/venv/bin:\$PATH
Next: cd $REPO && python3 scripts/v24/full64.py smoke tt && python3 scripts/v24/check_mac.py tt
EOF
