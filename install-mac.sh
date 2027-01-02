#!/bin/bash
# Cài PAOS lên máy Mac trắng bằng một lệnh (ADR-0081). Không cần mật khẩu quản trị, không cần Xcode,
# Homebrew hay Python có sẵn. Chạy lại lúc nào cũng được: phần đã có thì bỏ qua, tải dở thì tải tiếp.
#
#   curl -fsSL https://raw.githubusercontent.com/devndphuong/PAOS/main/install-mac.sh | bash
#   ... | bash -s -- --nhe      (bỏ phần nặng: vẽ tranh nền, viết kịch bản bằng AI trên máy)
set -euo pipefail

REPO="devndphuong/PAOS"
BRANCH="${PAOS_BRANCH:-main}"
HOME_DIR="$HOME/.paos"      # chương trình: xóa đi cài lại được
DATA_DIR="$HOME/PAOS"       # dữ liệu, video, mô hình: của bạn, bộ cài không bao giờ xóa
APP="$HOME_DIR/app"
TOOLS="$HOME_DIR/tools"
VENV="$HOME_DIR/venv"

say()  { printf '\n\033[1;34m▶ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
stop() { printf '\n\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }
# tải lại khi mạng chập chờn; dở dang thì không để lại tệp hỏng
get()  { curl -fL --retry 5 --retry-delay 3 --connect-timeout 30 -sS -o "$2.part" "$1" && mv "$2.part" "$2"; }

check_machine() {
  say "Kiểm tra máy"
  [ "$(uname -s)" = Darwin ] || stop "Lệnh này chỉ dành cho máy Mac."
  [ "$(id -u)" -ne 0 ] || stop "Đừng chạy bằng sudo. Chạy lại lệnh như người dùng bình thường."
  [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] ||
    stop "Máy này dùng chip Intel. PAOS cần MacBook chip Apple (M1 trở lên), vì các thư viện dựng hình không còn bản cho Intel."
  local version; version="$(sw_vers -productVersion)"
  [ "${version%%.*}" -ge 14 ] || stop "Cần macOS 14 trở lên, máy đang là $version. Vào Cài đặt hệ thống → Cài đặt chung → Cập nhật phần mềm."
  local free; free=$(df -g "$HOME" | awk 'NR==2 {print $4}')
  local need=25; [ "$LIGHT" = 1 ] && need=8
  [ -d "$DATA_DIR/ai" ] && need=5
  [ "$free" -ge "$need" ] || stop "Ổ đĩa còn ${free} GB, cần ít nhất ${need} GB trống."
  ok "macOS $version, chip Apple, còn ${free} GB trống"
}

install_tools() {
  say "Cài Python, ffmpeg và bộ chạy máy dịch"
  local mamba="$HOME_DIR/micromamba"
  [ -x "$mamba" ] || { get "https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-osx-arm64" "$mamba"; chmod +x "$mamba"; }
  local wanted=(python=3.12 pip ffmpeg llama.cpp nodejs)
  if [ ! -x "$TOOLS/bin/python3.12" ] || [ ! -x "$TOOLS/bin/ffprobe" ] || [ ! -x "$TOOLS/bin/llama-server" ] || [ ! -x "$TOOLS/bin/npm" ]; then
    MAMBA_ROOT_PREFIX="$HOME_DIR/mamba" "$mamba" create -y -q --no-rc -p "$TOOLS" --override-channels -c conda-forge "${wanted[@]}" </dev/null
  fi
  "$TOOLS/bin/ffmpeg" -hide_banner -encoders 2>/dev/null | grep libx264 >/dev/null || stop "Bản ffmpeg tải về thiếu bộ nén libx264."
  ok "$("$TOOLS/bin/python3.12" --version), ffmpeg, llama-server, Node.js"
}

install_app() {
  say "Tải PAOS"
  local fresh="$HOME_DIR/app.new"
  rm -rf "$fresh"; mkdir -p "$fresh"
  if [ -n "${PAOS_SRC:-}" ]; then
    (cd "$PAOS_SRC" && tar -cf - --exclude .git .) | tar -xf - -C "$fresh"
  else
    get "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" "$HOME_DIR/app.tgz"
    tar -xzf "$HOME_DIR/app.tgz" -C "$fresh" --strip-components 1; rm -f "$HOME_DIR/app.tgz"
  fi
  [ -f "$fresh/pyproject.toml" ] || stop "Tải mã nguồn chưa đủ, hãy chạy lại."
  if [ -x "$HOME_DIR/bin/paos" ] && [ -d "$APP" ]; then "$HOME_DIR/bin/paos" stop </dev/null || true; fi
  rm -rf "$APP"; mv "$fresh" "$APP"
  [ -x "$VENV/bin/python" ] || "$TOOLS/bin/python3.12" -m venv "$VENV"
  say "Cài thư viện của PAOS"
  "$VENV/bin/python" -m pip install --disable-pip-version-check -q --retries 10 --timeout 120 \
    --only-binary=:all: --no-binary=paos -c "$APP/scripts/mac/app.txt" -e "$APP[media]" </dev/null
  ok "PAOS đã nằm ở $APP"
}

write_commands() {
  say "Tạo lệnh và biểu tượng PAOS"
  mkdir -p "$HOME_DIR/bin" "$HOME/Applications/PAOS.app/Contents/MacOS" "$DATA_DIR/DB" "$DATA_DIR/ai"
  cat > "$HOME_DIR/bin/paos" <<'RUN'
#!/bin/bash
# Lệnh `paos`: đặt đường tới công cụ rồi chuyển cho paosctl.
P="$HOME/.paos"
export PATH="$P/venv/bin:$P/tools/bin:$P/ollama:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PYTHONUTF8=1 LANG="${LANG:-en_US.UTF-8}"
args=()
for a in "$@"; do  # đường dẫn tương đối vẫn đúng sau khi đổi thư mục
  if [ -e "$a" ] && [ "${a#/}" = "$a" ] && [ ${#args[@]} -ge 2 ]; then a="$PWD/$a"; fi
  args+=("$a")
done
case "${1:-app}" in
  update) curl -fsSL "https://raw.githubusercontent.com/devndphuong/PAOS/main/install-mac.sh" -o "$P/install.sh" && shift && exec bash "$P/install.sh" "$@" ;;
  setup)  cd "$P/app" && shift && exec python scripts/mac/setup.py "$@" ;;
  start)  cd "$P/app" && exec python scripts/paos_start.pyw ;;
esac
cd "$P/app" || exit 1
[ ${#args[@]} -gt 0 ] || args=(app)
exec python -m apps.paosctl "${args[@]}"
RUN
  chmod +x "$HOME_DIR/bin/paos"
  [ -f "$HOME_DIR/config.json" ] || printf '{\n  "data_dir": "%s"\n}\n' "$DATA_DIR/DB" > "$HOME_DIR/config.json"
  cat > "$HOME/Applications/PAOS.app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>PAOS</string>
  <key>CFBundleIdentifier</key><string>local.paos.app</string>
  <key>CFBundleExecutable</key><string>PAOS</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
  printf '#!/bin/bash\nexec "$HOME/.paos/bin/paos" app\n' > "$HOME/Applications/PAOS.app/Contents/MacOS/PAOS"
  chmod +x "$HOME/Applications/PAOS.app/Contents/MacOS/PAOS"
  local line='export PATH="$HOME/.paos/bin:$PATH"'
  grep -qsF "$line" "$HOME/.zprofile" || printf '\n# PAOS\n%s\n' "$line" >> "$HOME/.zprofile"
  ok "Biểu tượng PAOS nằm trong thư mục Ứng dụng của bạn ($HOME/Applications)"
}

main() {
  LIGHT=0
  for a in "$@"; do case "$a" in
    --nhe) LIGHT=1 ;;
    *) stop "Không hiểu lựa chọn: $a (chỉ có --nhe)" ;;
  esac; done
  check_machine
  mkdir -p "$HOME_DIR"
  install_tools
  install_app
  write_commands
  local extra=(); [ "$LIGHT" = 1 ] && extra=(--nhe)
  # máy không tự ngủ giữa chừng; một phần tải lỗi không làm hỏng các phần khác
  local missing=0
  caffeinate -i "$HOME_DIR/bin/paos" setup ${extra[@]+"${extra[@]}"} </dev/null || missing=1
  if [ -z "${PAOS_NO_OPEN:-}" ]; then say "Mở PAOS"; "$HOME_DIR/bin/paos" app </dev/null; fi
  printf '\n\033[1;32m══ PAOS đã cài xong ══\033[0m\n'
  printf '  Mở app : nhấn ⌘ + phím cách, gõ PAOS, Enter. Hoặc mở Terminal mới rồi gõ  paos\n'
  printf '  Cập nhật: paos update      Tắt: paos stop\n'
  [ "$missing" = 0 ] || printf '  \033[33mCòn phần chưa tải được (xem bảng ở trên). Gõ  paos update  để tải tiếp.\033[0m\n'
}

main "$@"
