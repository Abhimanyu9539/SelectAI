"""python -m selectai.synth build --profile small|large [--end-date YYYY-MM-DD] [--seed 42] [--recreate]"""
import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from selectai.config import get_settings
from selectai.synth.generate import build
from selectai.synth.load import load_database
from selectai.synth.profiles import PROFILES


def main(argv: list[str] | None = None) -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m selectai.synth")
    commands = parser.add_subparsers(dest="command", required=True)
    build_cmd = commands.add_parser("build", help="generate the CSVs, then load PLANT_DB and QUALITY_DB")
    build_cmd.add_argument("--profile", choices=sorted(PROFILES), required=True)
    build_cmd.add_argument("--end-date", type=date.fromisoformat, default=date.today() - timedelta(days=1),
                           help="last day of data (default: yesterday)")
    build_cmd.add_argument("--seed", type=int, default=settings.synth_seed)
    build_cmd.add_argument("--recreate", action="store_true", help="drop the databases first if they exist")
    args = parser.parse_args(argv)

    out_dir = Path(settings.generated_dir) / args.profile
    counts = build(args.profile, args.end_date, args.seed, out_dir)
    ro_password = settings.ro_password.get_secret_value()
    load_database(settings.plant_db_admin_url, "plant_db", out_dir / "plant_db", ro_password, args.recreate)
    load_database(settings.quality_db_admin_url, "quality_db", out_dir / "quality_db", ro_password, args.recreate)

    # The eval runner (Task 45) reads build.json to know the loaded data's last day, so it is written
    # only once both databases have loaded: a failed load leaves the previous build.json in place.
    info = {"profile": args.profile, "end_date": args.end_date.isoformat(), "seed": args.seed, "counts": counts}
    (out_dir / "build.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    for name, count in counts.items():
        print(name, count)


if __name__ == "__main__":
    main()
