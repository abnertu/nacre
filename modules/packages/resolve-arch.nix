# The Arch manager and name of a package from its catalog `arch` value:
# null or a string for pacman, `{ aur }` for the AUR, `{ lizardbyte }` for LizardByte.
name: value:
if value == null then
  {
    manager = "pacman";
    inherit name;
  }
else if builtins.isString value then
  {
    manager = "pacman";
    name = value;
  }
else if value ? aur then
  {
    manager = "aur";
    name = if value.aur == true then name else value.aur;
  }
else
  {
    manager = "lizardbyte";
    name = value.lizardbyte;
  }
