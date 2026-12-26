# Trencher Height Editor

Shorten Chronos and Trenchless Litematica schematics by removing paired 8-block segments from the lower and upper stations. The editor uses the lowest iron trapdoor in the `Core` region to estimate the Y level up to which the trencher mines.

## Windows executable

Download `TrencherHeightEditor.exe` from the repository's Releases page. Double-click it, browse for a `.litematic` file, and enter your target Y. The preview shows the closest reachable height, the number of blocks removed from each station, and the output filename. Choose a destination or save next to the source.

You can run the same executable from PowerShell.

```powershell
.\TrencherHeightEditor.exe "Trenchless 3w Overworld [+attachments].litematic" y70
.\TrencherHeightEditor.exe "Trenchless 3w Overworld [+attachments].litematic" y70 --dry-run
```

Omit the target to list the reachable heights. The default schematic placement is Y−59 in the Overworld and Y5 in the Nether. Set a different value in the GUI or pass `--origin-y` on the command line. Each output ends in `[yHEIGHT].litematic`, using the resulting trapdoor height. For example, a requested Y70 can produce `[y71].litematic`.

## Run from source

Use Python 3.11 or newer. The GUI uses Tkinter.

```powershell
python -m pip install -r requirements.txt
python shorten_trencher.py
python shorten_trencher.py "path\to\trencher.litematic" y70
```

## AI compliance

OpenAI Codex wrote the entire project. No human review of the code or documentation was performed. The editor has undergone automated checks. A human tested 10 generated schematics in Minecraft across several trencher types.
