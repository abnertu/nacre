# Invariants spanning several options; option types check single values.
{
  config,
  inputs,
  lib,
  pkgs,
  ...
}:
let
  users = config.users.users;
  # The packages by name alone; pkgs.extend would evaluate all of nixpkgs again.
  homePkgs = lib.foldl' (set: overlay: set // overlay set set) pkgs (
    import ./home/overlays.nix { inherit inputs config; }
  );
  inherit (config) deployment;
  inherit (config.programs.git) credentialStore;
  inherit (config.services) cifra;
  user = users.${deployment.username} or null;
  homes = map (value: value.homeDirectory) (builtins.attrValues users);
  etcNames = builtins.attrNames (lib.filterAttrs (_: entry: entry.enable) config.environment.etc);
  badName =
    name:
    name == ""
    || lib.hasPrefix "/" name
    || lib.hasSuffix "/" name
    || lib.any (part: part == "" || part == "." || part == "..") (lib.splitString "/" name);
  # Only an authored unit file carries wantedBy into [Install].
  unitAssertions = lib.mapAttrsToList (name: unit: {
    assertion = unit.wantedBy == [ ] || (unit.text != null && unit.overrideStrategy != "asDropin");
    message = "systemd.units.\"${name}\".wantedBy needs an authored unit; a packaged unit or drop-in keeps its own [Install]";
  }) (lib.filterAttrs (_: unit: unit.enable) config.systemd.units);
  unitFileAssertions = lib.concatLists (
    lib.mapAttrsToList (
      name: unit:
      lib.concatMap
        (
          option:
          map (file: {
            assertion = config.environment.etc ? ${file};
            message = "systemd.units.\"${name}\".${option} names ${file}, which is no environment.etc entry";
          }) unit.${option}
        )
        [
          "restartFiles"
          "reloadFiles"
        ]
    ) (lib.filterAttrs (_: unit: unit.enable) config.systemd.units)
  );
  unitPaths = lib.mapAttrsToList (
    name: unit:
    if unit.overrideStrategy == "asDropin" then
      "systemd/system/${name}.d/overrides.conf"
    else
      "systemd/system/${name}"
  ) (lib.filterAttrs (_: unit: unit.enable && unit.text != null) config.systemd.units);
  resolvedPackages = builtins.attrValues config.resolvedPackages;
  # Rules of the package registry; each message names the package and the owner.
  packageAssertions =
    lib.concatMap (
      entry:
      let
        inherit (entry) name;
        machine = config.packages.${name} or null;
        label = "packages.${name}";
        requiredBy = "${lib.concatStringsSep ", " entry.requiredBy} requires";
      in
      lib.optionals (machine != null) (
        lib.optionals (entry.requiredBy != [ ]) [
          {
            assertion = machine.enable && machine.manage;
            message = "${label} withdraws ${name}, which ${requiredBy}";
          }
          {
            assertion = machine.arch == null && machine.nix == null;
            message = "${label} changes the platform name of ${name}, which ${requiredBy}";
          }
        ]
        ++ [
          {
            assertion = machine.manage || machine.hold;
            message = "${label}.manage = false needs hold = true";
          }
          {
            assertion = machine.enable || entry.offeredBy != [ ];
            message = "${label}.enable = false names ${name}, which no Forma inventory offers";
          }
        ]
        # Only an inventory installs a Home Manager package, and no native
        # manager holds or names it.
        ++ lib.optionals entry.home [
          {
            assertion = !machine.hold && machine.manage && machine.arch == null;
            message = "${label}.hold, manage = false and arch do not apply: Home Manager installs ${name}";
          }
          {
            assertion = !entry.install || entry.owners != [ ];
            message = "${label} adds ${name}, which Home Manager installs only with its feature";
          }
        ]
      )
    ) resolvedPackages
    # tryEval turns a nixpkgs throw alias into a failed rule.
    ++
      map
        (entry: {
          assertion =
            let
              path = lib.splitString "." entry.nix;
              set = if entry.home then homePkgs else pkgs;
              found = builtins.tryEval (
                lib.hasAttrByPath path set && lib.isDerivation (lib.getAttrFromPath path set)
              );
            in
            found.success && found.value;
          message = "packages.${entry.name}.nix: nixpkgs has no package ${entry.nix}${
            lib.optionalString (entry.owners != [ ]) ", which ${lib.concatStringsSep ", " entry.owners} offers"
          }";
        })
        (
          lib.filter (
            entry:
            entry.install
            # Home Manager and NixOS install from nixpkgs.
            && (entry.home || (config.deployment.platform == "nixos" && !entry.archOnly))
          ) resolvedPackages
        )
    ++
      lib.mapAttrsToList
        (archName: entries: {
          assertion = builtins.length entries == 1;
          message = "packages ${
            lib.concatMapStringsSep " and " (entry: entry.name) entries
          } resolve to one Arch package, ${archName}";
        })
        (
          lib.groupBy (entry: entry.arch.name) (
            lib.filter (entry: entry.install && !entry.home) resolvedPackages
          )
        );
  inherit (builtins) storeDir;
  # A source is a Nix path to a regular file, or a string with store context;
  # a target is an absolute native path.
  kindAssertions =
    name: entry:
    let
      inherit (entry) source target;
      label = "environment.etc.\"${name}\"";
    in
    lib.optionals (entry.kind == "source") [
      {
        assertion =
          if builtins.isPath source then
            builtins.readFileType source == "regular"
          else
            builtins.hasContext source && lib.hasPrefix "${storeDir}/" source;
        message = "${label}.source must be a Nix path to a regular file or a store path with its context";
      }
    ]
    ++ lib.optionals (entry.kind == "target") [
      {
        assertion = lib.hasPrefix "/" target && !lib.hasPrefix "${storeDir}/" target && target != storeDir;
        message = "${label}.target must be an absolute path outside ${storeDir}";
      }
      {
        assertion = entry.mode == "0644" && entry.group == "root";
        message = "${label} is a symlink; it keeps the default mode and group";
      }
    ];
  etcAssertions = lib.concatMap (
    name:
    [
      {
        assertion = !builtins.elem name unitPaths;
        message = "environment.etc.\"${name}\" is the file of a systemd.units declaration";
      }
      {
        assertion = !badName name;
        message = "environment.etc.\"${name}\" must be a relative path without empty, . or .. components";
      }
      {
        assertion = !lib.any (other: lib.hasPrefix "${name}/" other) etcNames;
        message = "environment.etc.\"${name}\" is a directory of another entry";
      }
      {
        assertion = config.environment.etc.${name}.contentError == null;
        message = toString config.environment.etc.${name}.contentError;
      }
    ]
    ++ kindAssertions name config.environment.etc.${name}
  ) etcNames;
  systemUsers = config.users.systemUsers;
  # A sysusers.d name: lower case, at most 31 characters.
  accountName = name: builtins.match "[a-z_][a-z0-9_-]{0,30}" name != null;
  accountAssertions =
    map (name: {
      assertion = accountName name;
      message = "users.groups.\"${name}\" must match [a-z_][a-z0-9_-]{0,30}";
    }) (builtins.attrNames config.users.groups)
    ++ lib.concatLists (
      lib.mapAttrsToList (name: account: [
        {
          assertion = accountName name;
          message = "users.systemUsers.\"${name}\" must match [a-z_][a-z0-9_-]{0,30}";
        }
        {
          assertion = !users ? ${name};
          message = "users.systemUsers.\"${name}\" is also a login account in users.users";
        }
        {
          assertion = config.users.groups ? ${account.group};
          message = "users.systemUsers.\"${name}\".group ${account.group} is not declared in users.groups";
        }
      ]) systemUsers
    );
  # Targets whose features own a development path of their own.
  featureTargets = [
    ".config/nvim"
    ".config/hypr"
    ".claude/skills"
    ".agents/skills"
  ];
  developmentLinkAssertions = lib.concatLists (
    lib.mapAttrsToList (
      username: account:
      lib.concatMap (target: [
        {
          assertion = !badName target;
          message = "users.users.${username}.development.links.\"${target}\" must be a relative path without empty, . or .. components";
        }
        {
          assertion = lib.all (
            owned: target != owned && !lib.hasPrefix "${owned}/" target && !lib.hasPrefix "${target}/" owned
          ) featureTargets;
          message = "users.users.${username}.development.links.\"${target}\" overlaps a target with its own development path (neovimPath, hyprlandPath or skillsPath)";
        }
      ]) (builtins.attrNames account.development.links)
    ) users
  );
  guest = config.programs.winboat.guest;
  # Windows compares app, key and value names without case.
  caseUnique =
    names:
    let
      lower = map lib.toLower names;
    in
    builtins.length lower == builtins.length (lib.unique lower);
  registryValueMatches =
    entry:
    let
      inherit (entry) value;
    in
    {
      dword = builtins.isInt value && value >= 0 && value <= 4294967295;
      qword = builtins.isInt value && value >= 0;
      string = builtins.isString value;
      expandString = builtins.isString value;
      # Windows ends a multi-string value at its first empty string.
      multiString = builtins.isList value && !builtins.elem "" value;
    }
    .${entry.type};
  winboatAssertions = [
    {
      assertion = config.programs.winboat.enable || (guest.apps == { } && guest.registry == { });
      message = "programs.winboat.guest requires programs.winboat.enable = true";
    }
    {
      assertion = caseUnique (builtins.attrNames guest.apps);
      message = "programs.winboat.guest.apps names must differ in more than case";
    }
    {
      assertion = lib.all (
        app: app.arguments == [ ] || !lib.any (lib.hasPrefix "/D=") (lib.init app.arguments)
      ) (builtins.attrValues guest.apps);
      message = "programs.winboat.guest.apps arguments can hold /D= only as the last one, because the installer takes all text after it as the directory";
    }
    {
      # The v2 merge of attrsOf ignores a check on its names, so no type holds this rule.
      assertion = lib.all (key: builtins.match "(HKCU|HKLM)\\\\[^\\\\].*" key != null) (
        builtins.attrNames guest.registry
      );
      message = "programs.winboat.guest.registry keys must start with HKCU\\ or HKLM\\";
    }
    {
      assertion = caseUnique (builtins.attrNames guest.registry);
      message = "programs.winboat.guest.registry keys must differ in more than case";
    }
  ]
  ++ lib.concatLists (
    lib.mapAttrsToList (
      key: values:
      [
        {
          assertion = caseUnique (builtins.attrNames values);
          message = "programs.winboat.guest.registry.\"${key}\" value names must differ in more than case";
        }
      ]
      ++ lib.mapAttrsToList (name: entry: {
        assertion = registryValueMatches entry;
        message = "programs.winboat.guest.registry.\"${key}\".\"${name}\".value does not match type ${entry.type}";
      }) values
    ) guest.registry
  );
in
{
  assertions =
    etcAssertions
    ++ unitAssertions
    ++ unitFileAssertions
    ++ developmentLinkAssertions
    ++ [
      {
        assertion = !config.programs.winboat.enable || config.desktop.enable;
        message = "programs.winboat.enable requires desktop.enable = true";
      }
      {
        assertion =
          !config.programs.winboat.enable
          || (
            config.virtualization.enable
            && config.virtualization.kvm.enable
            && config.virtualization.podman.enable
          );
        message = "programs.winboat.enable requires virtualization with KVM and Podman enabled";
      }
      {
        assertion =
          let
            keys = map (argument: lib.head (lib.splitString "=" argument)) config.boot.grub.kernelParams;
          in
          keys == lib.unique keys;
        message = "boot.grub.kernelParams can declare each argument name only once";
      }
      {
        assertion = !config.services.gitlabRunner.enable || config.services.gitlabRunner.configFiles != [ ];
        message = "services.gitlabRunner.enable requires at least one public instance file";
      }
      {
        assertion =
          !config.services.gitlabRunner.enable
          || (config.virtualization.enable && config.virtualization.podman.enable);
        message = "services.gitlabRunner.enable requires virtualization.enable and virtualization.podman.enable";
      }
      {
        assertion = lib.all (name: builtins.match "[a-z][a-z0-9_-]*" name != null) (
          builtins.attrNames users
        );
        message = "login usernames must match [a-z][a-z0-9_-]*";
      }
      {
        assertion = user != null;
        message = "deployment.username must name a declared login user";
      }
    ]
    ++ map (name: {
      assertion = users ? ${name};
      message = "services.ssh.remote.authorizedKeys.\"${name}\" must name a declared login user";
    }) (builtins.attrNames config.services.ssh.remote.authorizedKeys)
    ++ [
      {
        assertion = user == null || user.admin;
        message = "the deployment user must be an administrator";
      }
      {
        assertion = user == null || config.role != "workstation" || user.profiles.workstation.enable;
        message = "the workstation role needs the deployment user's workstation profile";
      }
      {
        assertion = builtins.length homes == builtins.length (lib.unique homes);
        message = "login users must have distinct home directories";
      }
      {
        assertion = lib.all (
          image: !lib.elem ".." (lib.splitString "/" image)
        ) config.hardware.initramfs.images;
        message = "initramfs images must stay under /boot";
      }
      {
        assertion = !config.desktop.assistant.enable || config.desktop.assistant.socket != null;
        message = "desktop.assistant.enable needs desktop.assistant.socket, which the module of Premura sets";
      }
      {
        assertion = !config.desktop.assistant.voice.input.enable || config.desktop.assistant.enable;
        message = "desktop.assistant.voice.input.enable needs desktop.assistant.enable";
      }
      {
        assertion = !cifra.active || !config.services.gnomeKeyring.enable;
        message = "services.cifra.enable needs services.gnomeKeyring.enable = false";
      }
      {
        assertion = !cifra.active || config.desktop.sessionLock.active;
        message = "services.cifra.enable needs desktop.sessionLock.enable, because only the session lock opens its keyring";
      }
      {
        # An attribute of the derivation: a look into the package would build it
        # during the evaluation.
        assertion = !cifra.active || cifra.package ? socket;
        message = "services.cifra.enable needs a package of Cifra with user units, and ${cifra.package.name} has none";
      }
      {
        assertion =
          credentialStore != "secret-service" || config.services.gnomeKeyring.active || cifra.active;
        message = "programs.git.credentialStore = \"secret-service\" needs desktop.enable, and services.gnomeKeyring.enable or services.cifra.enable";
      }
      {
        assertion = credentialStore != "pass" || config.programs.pass.enable;
        message = "programs.git.credentialStore = \"pass\" needs programs.pass.enable";
      }
      {
        assertion =
          credentialStore == "none" || (config.resolvedPackages.git-credential-manager.install or false);
        message = "programs.git.credentialStore = \"${credentialStore}\" needs packages.git-credential-manager";
      }
    ]
    ++ accountAssertions
    ++ packageAssertions
    ++ winboatAssertions;
}
