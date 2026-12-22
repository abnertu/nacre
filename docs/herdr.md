# Herdr

The `dev` profile of an account supplies a workflow for parallel coding agents in separate Git worktrees:

| Part | Purpose |
| --- | --- |
| [Herdr](https://herdr.dev/) | Workspaces, tabs and panes for agents and editors |
| [Process Compose](https://github.com/F1bonacc1/process-compose) | Start, probe and log the services of a project |
| `pcw` from [herdr-compose](https://github.com/abnertu/herdr-compose) | One set of services and ports for each worktree |
| The `herdr-compose` plugin | Stop the services when Herdr removes a worktree |

Read the herdr-compose README to add a `process-compose.yaml` to a project and to start its services automatically.

## Configuration

Nacre links `~/.config/herdr/config.toml` as a read-only file. The Herdr settings screen cannot save to it. To change it, supply your own file:

```nix
# homes/alice/home.nix
{
  xdg.configFile."herdr/config.toml".source = ./files/herdr.toml;
}
```

The prefix is `alt` and the backtick key, because the Herdr default `ctrl+b` is page-up in Neovim. Press the prefix and then `?` to see all keys. The theme follows the palette of the terminal.

In a terminal without the Kitty keyboard protocol, `Esc` and a backtick within 100 ms also count as the prefix.

## Plugin

Each activation links the plugin into the Herdr registry. Herdr owns that registry, so these limits apply:

- To disable the plugin, run `herdr plugin disable herdr-compose` while Herdr runs. Later activations keep it disabled.
- When you turn off the `dev` profile, the entry stays. Before that, run `herdr plugin unlink herdr-compose`.

## Develop herdr-compose in place

This link replaces the plugin and the `pcw` command together:

```nix
users.users.alice.development.links.".local/share/herdr-compose" = "/home/alice/src/herdr-compose";
```
