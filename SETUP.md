# Sims 4 Mod Development Setup

## Environment

- **Platform:** Linux (Manjaro)
- **Game:** Windows version running via Steam Proton
- **Steam App ID:** 1222670

## Paths

| What | Path |
|------|------|
| Game install | `~/.local/share/Steam/steamapps/common/The Sims 4/` |
| Proton prefix | `~/.local/share/Steam/steamapps/compatdata/1222670/pfx/` |
| User data (Windows) | `drive_c/users/steamuser/Documents/Electronic Arts/The Sims 4/` |
| User data symlink | `./user-data` → full Proton path above |
| Mods folder | `./user-data/Mods/` |

## Notes

- Game uses Python 3.7
- Scripts are compiled to .pyc and zipped as .ts4script
- Game must be restarted to reload mods
