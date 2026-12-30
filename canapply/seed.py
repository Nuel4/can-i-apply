"""Add made-up applications so the admin page has something to show.

Run `python -m canapply.seed`. Running it again replaces the old samples. Use --clear to remove them.
"""
import argparse
import random

from dotenv import load_dotenv

from .api import database_url, load_posts, student_name
from .extract import ROOT
from .fit import COUNTRIES, Needs, check_fit
from .jobs import load_jobs
from .store import SAMPLE, Store


def add_samples(store: Store, students: int = 25) -> int:
    dice = random.Random(7)  # The same samples every time.
    jobs = load_jobs(ROOT / "data" / "jobs")
    posts, added = load_posts(jobs), 0
    store.clear_samples()
    for number in range(students):
        visitor = f"{SAMPLE}{number}"
        needs = Needs(country=dice.choice(COUNTRIES), workplace=dice.choice(["remote", "remote", "any"]),
                      study=dice.choice(["graduate", "student"]), sponsorship=dice.random() < 0.3)
        for job in dice.sample(jobs, dice.randint(1, 4)):
            fit = check_fit(posts[job.id][0], needs, job.info)
            added += store.apply(visitor, student_name(visitor), job.id, fit, needs.model_dump())
    return added


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clear", action="store_true", help="only remove the samples")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    store = Store(database_url())
    if args.clear:
        store.clear_samples()
        print("Samples removed")
    else:
        print(f"Added {add_samples(store)} made-up applications")


if __name__ == "__main__":
    main()
