# simctl - CLI Control for The Sims 4 

Control your sim from the command line. This project was born out of a desire to explore Sims 4 modding, and integrating it with other systems.

Implements a (hot reloading) TCP server mod and CLI client for controlling The Sims 4 externally. Enables automation, scripting, and AI-driven gameplay.


![Screenshot](screenshot.png)

## Architecture

```
┌─────────────────┐         TCP/8888         ┌──────────────────┐
│   CLI Client    │ ◄──────────────────────► │   Game Server    │
│  (simctl)       │         JSON             │  (simctl.ts4script) │
└─────────────────┘                          └──────────────────┘
```

- **Server**: Python mod running inside the game, hooks into EA's event system
- **Client**: Standalone Python CLI that sends commands and receives events

## Quick Start

```bash
# Test connection
simctl ping

# List what the sim has
simctl list inventory

# Watch game events
simctl watch

# Do an action
simctl chain fridge cook -w    # Cook from fridge, watch until done
```

## Commands

### Information
```bash
simctl list sims                # List all sims
simctl list objects [limit]     # List objects on lot
simctl list inventory           # List sim's inventory
simctl list careers             # List available careers
simctl list lots [filter]       # List available lots

simctl active                   # Show active sim info
simctl needs                    # Show sim's needs (hunger, energy, etc.)
simctl queue                    # Show interaction queue
simctl time                     # Show game time
simctl mood                     # Show sim's mood
simctl relationships            # Show sim's relationships
simctl whims                    # Show sim's whims (wants)
```

### Actions
```bash
simctl do <action> [target]     # Do an action by name
simctl chain <target> <actions> # Chain interactions on a target
simctl cancel                   # Cancel queued interactions

# Examples
simctl do eat fridge            # Eat from fridge
simctl chain toilet use flush   # Use toilet, then flush
simctl chain bed sleep -w       # Sleep, watch until done
```

### Game Control
```bash
simctl pause                    # Pause game
simctl play                     # Normal speed
simctl fast                     # Speed 2
simctl fastest                  # Speed 3
simctl resume                   # Resume and watch until idle
```

### Events
```bash
simctl watch                    # Stream all game events (Ctrl+C to stop)
simctl chain <target> <action> -w   # Watch events during action
```

Events include: `InteractionStart`, `InteractionComplete`, `MoodChange`, `SkillLevelChange`, `BuffBeganEvent`, `RelationshipChanged`, etc.

### Search
```bash
simctl search interactions <q>  # Search available interactions
simctl search objects <query>   # Search objects on lot
simctl search sims <query>      # Search sims by name
simctl find <object>            # Find object and show its interactions
```

### Inventory & Economy
```bash
simctl list inventory           # Show inventory
simctl sell <item>              # Sell item by name
simctl sell all                 # Sell all inventory items
simctl breed <frog1> <frog2>    # Breed two frogs
```

### Social & Travel
```bash
simctl call <sim>               # Phone call a sim
simctl travel <lot>             # Travel to a lot
simctl career <id>              # Join a career
simctl dialog                   # Show dialog options
simctl dialog <n>               # Select dialog option
```

## Chain Command

The `chain` command queues multiple interactions and can watch for completion:

```bash
# Basic chaining
simctl chain toilet use flush

# With watching (-w watches until idle, pauses when done)
simctl chain stove cook -w

# Speed control
simctl chain bed sleep -w -s fastest

# Named sequences (defined in shortcuts.yaml)
simctl chain fridge cook        # Expands to fridge_Grab -> cook
```

### Watch Behavior

With `-w`, the command:
1. Sets game speed (default: normal, or use `-s`)
2. Queues the interactions
3. Streams events until sim goes idle (`stand_Passive` or `sit_Passive`)
4. Pauses the game when complete

If an interaction fails (`InteractionExitedPipeline` without completion), it also pauses.

## Shortcuts

Common interactions can be aliased in `client/shortcuts.yaml`:

```yaml
shortcuts:
  cook: fridge_GrabSnackAutonomously
  shower: shower_TakeShower
  clean: cleanup_Dishes_Aggregate
  sleep: bed_Sleep

sequences:
  cook:
    - fridge_Grab
    - counter_PrepareFood
```

## Event System

The server hooks into EA's `TestEvent` system to broadcast:

- `InteractionStart` / `InteractionComplete` / `InteractionExitedPipeline`
- `MoodChange`, `BuffBeganEvent`
- `SkillLevelChange`
- `RelationshipChanged`
- `WhimCompleted`

Events are streamed as newline-delimited JSON over the watch connection.

## Development

### Hot Reload

In-game, you can call `simctl.reload` in the cheat menu (CTRL+ALT+C to open).
This allows changes to the server code to be reloaded at runtime without a game restart, but there is some minimal wrapper code around that which still requires a game reload to change.

```bash
simctl raw reload               # Reload handlers/events from source
```

This reloads Python modules from `src/scripts/simctl/` without restarting the game. The `__init__.py` (entry point) requires a full game restart.

### Files

```
src/scripts/simctl/
├── __init__.py          # Entry point, zone hook injection
├── simctl_server.py     # TCP server, non-blocking via selectors
├── handlers.py          # Command handlers (get_sims, push_interaction, etc.)
├── events.py            # Event broadcasting, EA event hooks
├── commands.py          # In-game cheat console commands
└── reloadtest.py        # Hot reload test module

client/
├── simctl               # CLI client (Python)
└── shortcuts.yaml       # Interaction shortcuts and sequences
```

### Building

```bash
make build               # Compile and package to simctl.ts4script
```

### Logs

- Game console: `[simctl] ...` messages
- Log file: `user-data/simctl.log`

## Requirements

- The Sims 4 (base game)
- Python 3.7+ (for client)
- Game running (server runs inside the game)

## Decompiling Game Scripts

The game's Python scripts are compiled to `.pyc` and stored in zip archives. To understand the game's internals:

### Paths

On Linux with Steam/Proton:

| What | Path |
|------|------|
| Game install | `~/.local/share/Steam/steamapps/common/The Sims 4/` |
| Game scripts | `<game>/Data/Simulation/Gameplay/*.zip` |
| Proton prefix | `~/.local/share/Steam/steamapps/compatdata/1222670/pfx/` |
| User data | `<proton>/drive_c/users/steamuser/Documents/Electronic Arts/The Sims 4/` |
| Mods folder | `<user-data>/Mods/` |

This project uses a symlink for convenience:
```bash
ln -s ~/.local/share/Steam/steamapps/compatdata/1222670/pfx/drive_c/users/steamuser/Documents/Electronic\ Arts/The\ Sims\ 4 user-data
```

### 1. Extract Game Archives

```bash
GAME="$HOME/.local/share/Steam/steamapps/common/The Sims 4"

cd decompiled
unzip "$GAME/Data/Simulation/Gameplay/simulation.zip" -d simulation
unzip "$GAME/Data/Simulation/Gameplay/core.zip" -d core
unzip "$GAME/Data/Simulation/Gameplay/base.zip" -d base
```

### 2. Decompile

```bash
# Decompile all .pyc files (uses uncompyle6 → decompyle3 → unpyc37 fallback)
python tools/decompile.py

# Decompile a specific subfolder (faster for targeted work)
python tools/decompile.py simulation

# Control parallelism
python tools/decompile.py -j 4 simulation
```

The decompiler tries multiple backends in order and handles timeouts for problematic files.

### 3. Browse Decompiled Source

```
decompiled/
├── base/           # Base game utilities
├── core/           # Core engine (sims4.*)
├── generated/      # Generated tuning classes
└── simulation/     # Game logic (interactions, objects, sims, etc.)
    ├── interactions/
    ├── objects/
    ├── sims/
    └── ...
```

Key areas for mod development:
- `simulation/interactions/` - How interactions work
- `simulation/objects/` - Object components and behaviors
- `simulation/sims/` - Sim info, needs, skills
- `core/sims4/commands.py` - Cheat console command registration

## Building

```bash
# Build and deploy to Mods folder
python tools/build.py simctl

# Build without deploying
python tools/build.py simctl --no-deploy

# Deploy .py source files (for hot-reload development)
python tools/build.py simctl --source
```

The build script:
1. Compiles `.py` to `.pyc` (or copies source with `--source`)
2. Packages into a `.ts4script` (zip) file
3. Copies to `user-data/Mods/`

## See Also

- `SETUP.md` - Development environment setup
- `client/shortcuts.yaml` - Customize shortcuts
