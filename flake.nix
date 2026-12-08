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
          pkgs.xvfb-run
          (pkgs.python3.withPackages (ps: [ ps.playwright ]))
        ];

        # Playwright's own Chromium doesn't run on NixOS, so we use this one.
        CHROMIUM_BIN = "${pkgs.chromium}/bin/chromium";
      };
    };
}
