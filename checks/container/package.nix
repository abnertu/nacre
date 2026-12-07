# A package that only the full container generation declares. The
# withdrawal generation leaves this module out, so its update removes tree.
{
  packages.tree = { };
  # The update replaces the repository tree with this build; the withdrawal
  # generation drops both, so its update removes the package.
  arch.patched = [
    {
      name = "tree";
      version = "0.0.1-1";
      marker = "nacre-fixture-1";
      pkgbuild = "${./patched-tree}";
    }
  ];
}
