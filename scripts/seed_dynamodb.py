"""Seed DynamoDB Farmers table and upload any local Punjabi/Marwari voice clips to S3.

Usage:
    py scripts/seed_dynamodb.py --region ap-south-1 --farmers-table pala-alert-farmers --voice-bucket <bucket>
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common.db import DynamoRepository  # noqa: E402
from common.seed_data import SEED_FARMERS  # noqa: E402


def upload_recorded_clips(bucket_name: str, region: str) -> int:
    import boto3

    audio_root = ROOT / "assets" / "audio" / "recorded"
    if not audio_root.exists():
        print(f"No recorded clips folder found at {audio_root} (skipping S3 upload).")
        return 0

    s3 = boto3.client("s3", region_name=region)
    uploaded = 0
    for mp3 in audio_root.rglob("*.mp3"):
        rel = mp3.relative_to(ROOT / "assets" / "audio").as_posix()
        s3.upload_file(str(mp3), bucket_name, rel, ExtraArgs={"ContentType": "audio/mpeg"})
        print(f"Uploaded s3://{bucket_name}/{rel}")
        uploaded += 1
    return uploaded


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Pala Alert DynamoDB and S3 voice clips")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"))
    parser.add_argument("--farmers-table", default=os.environ.get("FARMERS_TABLE", "pala-alert-farmers"))
    parser.add_argument("--voice-bucket", default=os.environ.get("VOICE_BUCKET", ""))
    args = parser.parse_args()

    repo = DynamoRepository(farmers_table=args.farmers_table, region_name=args.region)
    count = repo.seed_farmers(SEED_FARMERS)
    print(f"Seeded {count} farmers into DynamoDB table '{args.farmers_table}' ({args.region}).")

    if args.voice_bucket:
        clips = upload_recorded_clips(args.voice_bucket, args.region)
        print(f"Uploaded {clips} regional voice clips to S3 bucket '{args.voice_bucket}'.")


if __name__ == "__main__":
    main()
