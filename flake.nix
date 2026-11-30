{
  description = "Cinephage living-room system";

  inputs.nixpkgs.url = "tarball+https://releases.nixos.org/nixos/unstable/nixos-26.11pre1124497.0bb8272318b4/nixexprs.tar.xz?rev=0bb8272318b4ca41bf0edc6224df3e3e3046b70d&lastModified=1795085501";

  outputs = { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfreePredicate = pkg: lib.getName pkg == "widevine-cdm";
      };
      modules = [
        ./hosts/cinephage
        ./modules/desktop.nix
        ./modules/media.nix
        ./modules/watch.nix
      ];
      hardware = ./hosts/cinephage/hardware-configuration.nix;
      appliance = { config, ... }: {
        nixpkgs.pkgs = pkgs;
        assertions = [{
          assertion = config.users.users.cinephage.openssh.authorizedKeys.keyFiles != [ ];
          message = "Add hosts/cinephage/authorized-keys with your public key(s) and use a path: flake reference.";
        }];
      };
    in {
      nixosConfigurations.cinephage = lib.nixosSystem {
        modules = modules ++ [ appliance {
          imports = lib.optional (builtins.pathExists hardware) hardware;
          boot.loader.efi.canTouchEfiVariables = lib.mkDefault true;
        } ];
      };
      nixosConfigurations.cinephage-image = lib.nixosSystem {
        modules = modules ++ [ appliance ./hosts/cinephage/image.nix ];
      };
      checks.${system}.tv-session = import ./tests/tv-session.nix {
        inherit pkgs modules;
      };
    };
}
