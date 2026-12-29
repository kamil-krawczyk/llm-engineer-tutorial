{ pkgs ? import <nixpkgs> {} }:

pkgs.mkShell {
  name = "llm-engineer-tutorial";

  packages = with pkgs; [
    python312
    uv
    sqlite
    jq
    git
    curl
  ];

  shellHook = ''
    export UV_PYTHON="${pkgs.python312}/bin/python3.12"
    export UV_PYTHON_PREFERENCE="only-system"
    echo "Środowisko llm-engineer-tutorial gotowe ($(python3 --version), $(uv --version))."
  '';
}
