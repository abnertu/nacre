# A machine home module that reads the machine and the account.
{ nacreConfig, user, ... }:
{
  home.file."nacre-identity".text = "${user.description}@${nacreConfig.networking.hostname.name}\n";
}
