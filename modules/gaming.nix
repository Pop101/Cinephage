{ pkgs, ... }:

{
  programs.steam = {
    enable = true;
    extest.enable = true;
    # Use Valve's client-managed Proton builds. Include the same Gamescope
    # package inside Steam's runtime so games can opt in via Launch Options.
    extraPackages = [ pkgs.gamescope ];
    package = pkgs.steam.override {
      steam-unwrapped = pkgs.steam-unwrapped.overrideAttrs (old: {
        postInstall = old.postInstall + ''
          substituteInPlace "$out/share/applications/steam.desktop" \
            --replace-fail $'\nExec=steam %U\n' $'\nExec=steam -gamepadui %U\n'
        '';
      });
    };
  };

  programs.gamescope.enable = true;
}
