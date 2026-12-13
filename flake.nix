{
  description = "Does \"Reject all\" work on Czech websites?";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      pkgs = nixpkgs.legacyPackages.x86_64-linux;
    in
    {
      devShells.x86_64-linux.default = pkgs.mkShell {
        packages = [
          pkgs.chromium
          pkgs.pyright
          (pkgs.python3.withPackages (ps: [
            ps.playwright
            ps.pytest
            ps.pandas
            ps.pyarrow
            ps.ipykernel
            ps.papermill
            ps.scikit-learn
            ps.statsmodels
            ps.seaborn
            ps.matplotlib
            ps.pillow
            ps.tldextract
            ps.ruff
          ]))
        ];

        # Playwright's own Chromium doesn't run on NixOS, so we use this one.
        CHROMIUM_BIN = "${pkgs.chromium}/bin/chromium";

        shellHook = ''
          export PYTHONPATH="$PWD''${PYTHONPATH:+:$PYTHONPATH}"
          git config core.hooksPath hooks
        '';
      };
    };
}
