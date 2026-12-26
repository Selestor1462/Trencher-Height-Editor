"""Shorten a Chronos or Trenchless .litematic by trimming both stations."""

import argparse
from copy import deepcopy
from dataclasses import dataclass, replace
import gzip
from io import BytesIO
from pathlib import Path
import re
import sys
import time

import nbtlib
from litemapy.storage import LitematicaBitArray


TILE = 8
AXES = "xyz"
HEIGHT_SUFFIX = re.compile(r"\s*\[y?-?\d+\]\s*$", re.IGNORECASE)
EXTRA_DATA = ("Entities", "TileEntities", "PendingBlockTicks", "PendingFluidTicks")


@dataclass
class Region:
    tag: nbtlib.Compound
    low: tuple
    size: tuple
    rows: tuple
    bits: int
    names: tuple

    @classmethod
    def read(cls, tag):
        size = tuple(int(tag["Size"][axis]) for axis in AXES)
        width, height, depth = map(abs, size)
        if not width or not height or not depth:
            raise ValueError("A schematic region has zero size.")
        low = tuple(
            int(tag["Position"][axis]) + min(0, extent + 1)
            for axis, extent in zip(AXES, size)
        )
        names = tuple(str(state["Name"]) for state in tag["BlockStatePalette"])
        bits = max(2, (len(names) - 1).bit_length())
        area = width * depth
        blocks = tuple(LitematicaBitArray.from_nbt_long_array(
            tag["BlockStates"], area * height, bits
        ))
        if any(index >= len(names) for index in blocks):
            raise ValueError("A region has an invalid block palette index.")
        rows = tuple(blocks[i:i + area] for i in range(0, len(blocks), area))
        return cls(tag, low, size, rows, bits, names)

    @property
    def bottom(self):
        return self.low[1]

    @property
    def end(self):
        return self.bottom + len(self.rows)

    @property
    def dimensions(self):
        return abs(self.size[0]), len(self.rows), abs(self.size[2])

    def write(self):
        height = len(self.rows) if self.size[1] > 0 else -len(self.rows)
        self.tag["Size"]["y"] = nbtlib.Int(height)
        self.tag["Position"]["y"] = nbtlib.Int(self.bottom - min(0, height + 1))
        if abs(self.size[1]) != len(self.rows):
            packed = LitematicaBitArray(len(self.rows) * len(self.rows[0]), self.bits)
            for index, block in enumerate(block for row in self.rows for block in row):
                packed[index] = block
            self.tag["BlockStates"] = packed._to_nbt_long_array()


def station_names(regions):
    names = {name.casefold(): name for name in regions}
    for lower, upper in (
        ("back segments", "top return"),
        ("lower station", "upper station"),
        ("bottom station", "top station"),
    ):
        if lower in names and upper in names:
            return names[lower], names[upper], names.get("core")
    raise ValueError("Expected separate Chronos or Trenchless station regions.")


def origin_y(path, metadata, override):
    if override is not None:
        return override
    name = f"{path.stem} {metadata.get('Name', '')}".casefold()
    if "nether" in name or re.search(r"sub[- ]roof", name):
        return 5
    if "overworld" in name or re.search(r"\(1\.(17[+-]|18\+)\)", name):
        return -59
    raise ValueError("Could not infer the placement Y.")


def trapdoor_y(core):
    trapdoors = {i for i, name in enumerate(core.names) if name == "minecraft:iron_trapdoor"}
    for y, row in enumerate(core.rows, start=core.bottom):
        if trapdoors.intersection(row):
            return y
    raise ValueError("Core contains no iron trapdoors.")


def repeat_lengths(rows, period):
    """Count matching layers on either side of each candidate splice."""
    matches = [a == b for a, b in zip(rows, rows[period:])]
    forward = [0] * (len(matches) + 1)
    backward = [0] * (len(matches) + 1)
    for index, match in enumerate(matches):
        if match:
            backward[index + 1] = backward[index] + 1
    for index in range(len(matches) - 1, -1, -1):
        if matches[index]:
            forward[index] = forward[index + 1] + 1
    return zip(backward, forward)


def find_cut(regions, station_name, main_duper, short_upper, mixed_upper):
    station = regions[station_name]
    protected = [region for name, region in regions.items() if name != station_name]
    after_duper = main_duper.end if main_duper else None
    # The wide sub-roof return has an eight-layer interval before its six-layer
    # run. Keep that run and its end cap intact when trimming the interval.
    has_six_layer_run = mixed_upper and any(
        left + right >= 12 for left, right in repeat_lengths(station.rows, 6)
    )
    candidates = []
    for index, (left, right) in enumerate(repeat_lengths(station.rows, TILE)):
        start = station.bottom + index
        end = start + TILE
        above_duper = after_duper is not None and start >= after_duper + 2
        regular = left >= 2 and right >= 2 and left + right >= TILE
        short = short_upper and left >= 2 and right >= 2 and left + right >= 6
        transition = has_six_layer_run and above_duper and left >= 1 and right >= 2
        if not (regular or short or transition):
            continue
        if any(start < region.end + 2 and end > region.bottom - 2 for region in protected):
            continue
        candidates.append(((above_duper, regular, left + right, min(left, right), start), start))
    return max(candidates)[1] if candidates else None


def apply_cut(regions, station_name, start):
    station = regions[station_name]
    index = start - station.bottom
    station.rows = station.rows[:index] + station.rows[index + TILE:]
    for name, region in regions.items():
        if name != station_name and region.bottom >= start + TILE:
            x, y, z = region.low
            region.low = x, y - TILE, z


def plan_cuts(regions, lower, upper):
    trial = {name: replace(region) for name, region in regions.items()}
    duper = next((region for name, region in trial.items() if name.casefold() in ("duper", "tnt")), None)
    short_upper = len(trial[upper].rows) <= 45
    mixed_upper = short_upper and upper.casefold() == "upper station"
    pairs = []
    while True:
        lower_cut = find_cut(trial, lower, None, False, False)
        upper_cut = find_cut(trial, upper, duper, short_upper, mixed_upper)
        if lower_cut is None or upper_cut is None:
            return pairs
        # Applying the upper splice first keeps the lower splice's Y unchanged.
        apply_cut(trial, upper, upper_cut)
        apply_cut(trial, lower, lower_cut)
        pairs.append((lower_cut, upper_cut))
        mixed_upper = False


def write_output(schematic, regions, path, name):
    for region in regions.values():
        region.write()
    metadata = schematic["Metadata"]
    dimensions = [
        max(region.low[i] + region.dimensions[i] for region in regions.values())
        - min(region.low[i] for region in regions.values())
        for i in range(3)
    ]
    metadata["EnclosingSize"] = nbtlib.Compound({
        axis: nbtlib.Int(value) for axis, value in zip(AXES, dimensions)
    })
    metadata["TotalVolume"] = nbtlib.Int(sum(len(r.rows) * len(r.rows[0]) for r in regions.values()))
    metadata["TotalBlocks"] = nbtlib.Int(sum(
        region.names[block] != "minecraft:air"
        for region in regions.values() for row in region.rows for block in row
    ))
    metadata["Name"] = nbtlib.String(name)
    metadata["TimeModified"] = nbtlib.Long(time.time_ns() // 1_000_000)
    data = BytesIO()
    schematic.write(data)
    with path.open("xb") as output:
        output.write(gzip.compress(data.getvalue()))


@dataclass
class Trencher:
    source: Path
    schematic: nbtlib.File
    regions: dict
    lower: str
    upper: str
    core_y: int
    pairs: list

    def placement_y(self, override=None):
        return origin_y(self.source, self.schematic["Metadata"], override)

    def current_y(self, placement):
        return placement + self.core_y

    def minimum_y(self, placement):
        return self.current_y(placement) - len(self.pairs) * TILE

    def closest_height(self, placement, target):
        current = self.current_y(placement)
        count = min(range(len(self.pairs) + 1), key=lambda n: (abs(current - n * TILE - target), n))
        return current - count * TILE, count

    def output_path(self, folder, height):
        name = HEIGHT_SUFFIX.sub("", self.source.stem).rstrip()
        return folder / f"{name} [y{height}].litematic"

    def save(self, output, count):
        schematic = deepcopy(self.schematic)
        regions = {
            name: replace(region, tag=schematic["Regions"][name])
            for name, region in self.regions.items()
        }
        for lower_cut, upper_cut in self.pairs[:count]:
            apply_cut(regions, self.upper, upper_cut)
            apply_cut(regions, self.lower, lower_cut)
        output.parent.mkdir(parents=True, exist_ok=True)
        write_output(schematic, regions, output, output.stem)


def load_trencher(path):
    schematic = nbtlib.load(path)
    regions = {name: Region.read(tag) for name, tag in schematic["Regions"].items()}
    lower, upper, core = station_names(regions)
    if core is None or regions[lower].end > regions[upper].bottom:
        raise ValueError("Expected a Core between the lower and upper stations.")
    for name in (lower, upper):
        if any(len(regions[name].tag.get(field, ())) for field in EXTRA_DATA):
            raise ValueError(f"{name} has entities or scheduled ticks that need manual handling.")
    core_y = trapdoor_y(regions[core])
    pairs = plan_cuts(regions, lower, upper)
    return Trencher(path, schematic, regions, lower, upper, core_y, pairs)


def parse_y(text):
    return int(text.strip().lower().removeprefix("y"))


def run(args):
    trencher = load_trencher(args.input)
    try:
        origin = trencher.placement_y(args.origin_y)
    except ValueError as error:
        raise ValueError(f"{error} Supply --origin-y.") from error
    current = trencher.current_y(origin)
    minimum = trencher.minimum_y(origin)
    print(f"Placement Y {origin}. Lowest core trapdoor at Y{current}.")
    print(f"Reachable core heights run from Y{current} to Y{minimum} in {TILE}-block steps.")
    if args.target is None:
        return

    requested = parse_y(args.target)
    actual, count = trencher.closest_height(origin, requested)
    if count == 0:
        print(f"Closest achievable height to Y{requested} is the current Y{current}.")
        return

    path = trencher.output_path(args.output_dir or args.input.parent, actual)
    print(f"Requested Y{requested}. Result Y{actual}. Remove {count * TILE} blocks per station.")
    if args.dry_run:
        print(f"Would save {path}")
        return
    trencher.save(path, count)
    print(f"Saved {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?", help="source .litematic (omit to open the GUI)")
    parser.add_argument("target", nargs="?", help="desired Y of the lowest core iron trapdoor, e.g. y70")
    parser.add_argument("--origin-y", type=int, help="world Y where schematic Y=0 will be placed")
    parser.add_argument("--dry-run", action="store_true", help="preview the cut without writing")
    parser.add_argument("--output-dir", type=Path, help="folder for the output (default: beside input)")
    args = parser.parse_args()
    if args.input is None:
        if len(sys.argv) > 1:
            parser.error("CLI options require an input schematic.")
        from trencher_gui import launch

        launch(load_trencher)
        return
    try:
        run(args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
