# Development links: home targets linked to local paths, so an edit applies
# without a deployment. Each link replaces the declared source of its target.
{
  config,
  lib,
  user,
  ...
}:
let
  inherit (user.development) links;
  relative = path: lib.removePrefix "${config.home.homeDirectory}/" path;
  # Home Manager keys an XDG file by its absolute path and a home file by its
  # name. A link uses the option that its declaration uses, so it replaces that
  # declaration instead of conflicting with it.
  xdgDirectories = {
    configFile = relative config.xdg.configHome;
    dataFile = relative config.xdg.dataHome;
    stateFile = relative config.xdg.stateHome;
    cacheFile = relative config.xdg.cacheHome;
  };
  inside = directory: target: lib.hasPrefix "${directory}/" target;
  file = path: {
    source = lib.mkForce (config.lib.file.mkOutOfStoreSymlink path);
    recursive = lib.mkForce false;
  };
  linksUnder =
    directory:
    lib.mapAttrs' (
      target: path: lib.nameValuePair (lib.removePrefix "${directory}/" target) (file path)
    ) (lib.filterAttrs (target: _: inside directory target) links);
  homeLinks = lib.filterAttrs (
    target: _: !lib.any (directory: inside directory target) (builtins.attrValues xdgDirectories)
  ) links;
  # A declared file inside a linked directory would be written into the source.
  nested = lib.filter (target: lib.any (link: inside link target) (builtins.attrNames links)) (
    map (entry: entry.target) (lib.filter (entry: entry.enable) (builtins.attrValues config.home.file))
  );
in
{
  xdg = lib.mapAttrs (_: linksUnder) xdgDirectories;
  home.file = lib.mapAttrs (_: file) homeLinks;

  assertions = [
    {
      assertion = nested == [ ];
      message = "development.links: these files are declared inside a linked directory: ${lib.concatStringsSep ", " nested}";
    }
  ];

  home.activation.checkDevelopmentLinks = lib.mkIf (links != { }) (
    lib.hm.dag.entryBefore [ "checkLinkTargets" ] ''
      for path in ${lib.escapeShellArgs (builtins.attrValues links)}; do
        if [[ ! -e $path ]]; then
          printf 'Missing development link source: %s\n' "$path" >&2
          exit 1
        fi
      done
    ''
  );
}
