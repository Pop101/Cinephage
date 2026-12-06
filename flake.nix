{
  description = "Cinephage living-room system";

  inputs.nixpkgs.url = "tarball+https://releases.nixos.org/nixos/unstable/nixos-26.11pre1124497.0bb8272318b4/nixexprs.tar.xz?rev=0bb8272318b4ca41bf0edc6224df3e3e3046b70d&lastModified=1795085501";

  outputs = { self, nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfreePredicate = pkg: builtins.elem (lib.getName pkg) [
          "steam"
          "steam-unwrapped"
          "widevine-cdm"
        ];
      };
      modules = [
        ./hosts/cinephage
        ./modules/desktop.nix
        ./modules/gaming.nix
        ./modules/media.nix
        ./modules/watch.nix
      ];
      hardware = ./hosts/cinephage/hardware-configuration.nix;
      appliance = {
        nixpkgs.pkgs = pkgs;
        nix.registry.nixpkgs.flake = nixpkgs;
      };
    in {
      nixosConfigurations.cinephage = lib.nixosSystem {
        modules = modules ++ [ appliance {
          imports = lib.optional (builtins.pathExists hardware) hardware;
          boot.loader.efi.canTouchEfiVariables = lib.mkDefault true;
        } ];
      };
      nixosConfigurations.cinephage-image = lib.nixosSystem {
        modules = modules ++ [ appliance ./hosts/cinephage/image.nix ./modules/recovery.nix {
          environment.etc."cinephage/revision".text = self.rev or (
            if builtins.pathExists ./.cinephage-revision
            then builtins.readFile ./.cinephage-revision else "local"
          );
        } ];
      };
      packages.${system}.readme-screenshots = import ./tests/tv-session.nix {
        inherit pkgs modules;
        readmeScreenshots = true;
      };
      checks.${system} = {
        recovery = import ./tests/recovery.nix { inherit pkgs; };
        tv-session = import ./tests/tv-session.nix { inherit pkgs modules; };
      };
    };
}
