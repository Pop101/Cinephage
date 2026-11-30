{ modulesPath, ... }:

{
  imports = [ (modulesPath + "/virtualisation/disk-image.nix") ];

  image = {
    baseName = "cinephage";
    format = "raw";
  };
  virtualisation.diskSize = "auto";
  boot.loader.efi.canTouchEfiVariables = false;
  documentation.info.enable = false;

  # A flashed disk may move between USB, SATA, NVMe and VM controllers.
  hardware.enableAllHardware = true;
}
