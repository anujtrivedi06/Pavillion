"""
Pavilion — Pub/Sub Infrastructure Setup
Run this once to create all required Pub/Sub topics and subscriptions,
and to set up the BigQuery dataset and table for analytics logging.

Usage:
    python infrastructure/pubsub_setup.py --project YOUR_PROJECT_ID

Prerequisites:
    pip install google-cloud-pubsub google-cloud-bigquery
    gcloud auth application-default login
"""

import argparse
import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("pavilion.setup")


# ── Pub/Sub configuration ──────────────────────────────────────────────────────
TOPICS = [
    {
        "id": "pavilion-ball-events",
        "description": "Live ball-by-ball events from the Cricbuzz poller",
    },
    {
        "id": "pavilion-commentary-output",
        "description": "Rephrased commentary output from the Commentary Agent",
    },
    {
        "id": "pavilion-pressure-output",
        "description": "Pressure index output from the Pressure Agent",
    },
]

SUBSCRIPTIONS = [
    {
        "id": "pavilion-ball-events-sub",
        "topic": "pavilion-ball-events",
        "ack_deadline": 60,
        "description": "Main subscription — consumed by the Orchestrator Agent",
    },
    {
        "id": "pavilion-commentary-sub",
        "topic": "pavilion-commentary-output",
        "ack_deadline": 30,
        "description": "Commentary output subscription — consumed by the frontend push endpoint",
    },
    {
        "id": "pavilion-pressure-sub",
        "topic": "pavilion-pressure-output",
        "ack_deadline": 30,
        "description": "Pressure output subscription — consumed by the frontend push endpoint",
    },
]

# ── BigQuery configuration ─────────────────────────────────────────────────────
BQ_DATASET = "pavilion_analytics"
BQ_TABLES = [
    {
        "id": "ball_events",
        "description": "Every ball event processed by the Orchestrator Agent",
        "schema": [
            {"name": "match_id",    "type": "STRING",    "mode": "REQUIRED"},
            {"name": "event_type",  "type": "STRING",    "mode": "REQUIRED"},
            {"name": "commentary",  "type": "STRING",    "mode": "NULLABLE"},
            {"name": "timestamp",   "type": "TIMESTAMP", "mode": "REQUIRED"},
            {"name": "runs",        "type": "INTEGER",   "mode": "NULLABLE"},
            {"name": "wickets",     "type": "INTEGER",   "mode": "NULLABLE"},
            {"name": "overs",       "type": "FLOAT",     "mode": "NULLABLE"},
        ],
    },
    {
        "id": "commentary_log",
        "description": "All rephrased commentary lines with persona metadata",
        "schema": [
            {"name": "match_id",        "type": "STRING",    "mode": "REQUIRED"},
            {"name": "timestamp",       "type": "TIMESTAMP", "mode": "REQUIRED"},
            {"name": "raw_commentary",  "type": "STRING",    "mode": "NULLABLE"},
            {"name": "rephrased",       "type": "STRING",    "mode": "NULLABLE"},
            {"name": "expertise_level", "type": "STRING",    "mode": "NULLABLE"},
            {"name": "voice_persona",   "type": "STRING",    "mode": "NULLABLE"},
        ],
    },
    {
        "id": "pressure_log",
        "description": "Pressure index scores per over",
        "schema": [
            {"name": "match_id",      "type": "STRING",    "mode": "REQUIRED"},
            {"name": "timestamp",     "type": "TIMESTAMP", "mode": "REQUIRED"},
            {"name": "score",         "type": "INTEGER",   "mode": "REQUIRED"},
            {"name": "explanation",   "type": "STRING",    "mode": "NULLABLE"},
            {"name": "overs",         "type": "FLOAT",     "mode": "NULLABLE"},
            {"name": "wickets",       "type": "INTEGER",   "mode": "NULLABLE"},
        ],
    },
]


def setup_pubsub(project_id: str):
    """Creates all Pub/Sub topics and subscriptions."""
    from google.cloud import pubsub_v1
    from google.api_core.exceptions import AlreadyExists

    publisher = pubsub_v1.PublisherClient()
    subscriber = pubsub_v1.SubscriberClient()

    logger.info(f"\n{'='*50}")
    logger.info("Setting up Cloud Pub/Sub")
    logger.info(f"{'='*50}")

    # Create topics
    for topic_cfg in TOPICS:
        topic_path = publisher.topic_path(project_id, topic_cfg["id"])
        try:
            publisher.create_topic(request={"name": topic_path})
            logger.info(f"✅ Created topic: {topic_cfg['id']}")
        except AlreadyExists:
            logger.info(f"⏭️  Topic already exists: {topic_cfg['id']}")

    # Create subscriptions
    for sub_cfg in SUBSCRIPTIONS:
        sub_path = subscriber.subscription_path(project_id, sub_cfg["id"])
        topic_path = publisher.topic_path(project_id, sub_cfg["topic"])
        try:
            with subscriber:
                subscriber.create_subscription(
                    request={
                        "name": sub_path,
                        "topic": topic_path,
                        "ack_deadline_seconds": sub_cfg["ack_deadline"],
                        "message_retention_duration": {"seconds": 600},
                        "retry_policy": {
                            "minimum_backoff": {"seconds": 10},
                            "maximum_backoff": {"seconds": 600},
                        },
                    }
                )
            logger.info(f"✅ Created subscription: {sub_cfg['id']} → {sub_cfg['topic']}")
        except AlreadyExists:
            logger.info(f"⏭️  Subscription already exists: {sub_cfg['id']}")


def setup_bigquery(project_id: str):
    """Creates the BigQuery dataset and analytics tables."""
    from google.cloud import bigquery
    from google.api_core.exceptions import Conflict

    client = bigquery.Client(project=project_id)

    logger.info(f"\n{'='*50}")
    logger.info("Setting up BigQuery")
    logger.info(f"{'='*50}")

    # Create dataset
    dataset_ref = bigquery.Dataset(f"{project_id}.{BQ_DATASET}")
    dataset_ref.location = "US"
    dataset_ref.description = "Pavilion cricket analytics — ball events, commentary, pressure index"
    try:
        client.create_dataset(dataset_ref)
        logger.info(f"✅ Created BigQuery dataset: {BQ_DATASET}")
    except Conflict:
        logger.info(f"⏭️  BigQuery dataset already exists: {BQ_DATASET}")

    # Create tables
    for table_cfg in BQ_TABLES:
        table_id = f"{project_id}.{BQ_DATASET}.{table_cfg['id']}"
        schema = [
            bigquery.SchemaField(
                col["name"], col["type"], mode=col.get("mode", "NULLABLE")
            )
            for col in table_cfg["schema"]
        ]
        table = bigquery.Table(table_id, schema=schema)
        table.description = table_cfg["description"]

        # Partition by timestamp for cost-efficient queries
        table.time_partitioning = bigquery.TimePartitioning(
            type_=bigquery.TimePartitioningType.DAY,
            field="timestamp",
        )

        try:
            client.create_table(table)
            logger.info(f"✅ Created BigQuery table: {table_cfg['id']}")
        except Conflict:
            logger.info(f"⏭️  BigQuery table already exists: {table_cfg['id']}")


def setup_gcs_bucket(project_id: str):
    """Creates the GCS bucket for TTS audio files."""
    from google.cloud import storage
    from google.api_core.exceptions import Conflict

    client = storage.Client(project=project_id)
    bucket_name = f"pavilion-audio-{project_id}"

    logger.info(f"\n{'='*50}")
    logger.info("Setting up Cloud Storage")
    logger.info(f"{'='*50}")

    try:
        bucket = client.create_bucket(bucket_name, location="US")
        # Make bucket publicly readable (files served via CDN)
        bucket.iam_configuration.uniform_bucket_level_access_enabled = True
        bucket.patch()

        # Set lifecycle rule to delete audio files after 7 days
        bucket.add_lifecycle_delete_rule(age=7)
        bucket.patch()

        logger.info(f"✅ Created GCS bucket: {bucket_name}")
        logger.info(f"   Add this to your .env: TTS_AUDIO_BUCKET={bucket_name}")
    except Conflict:
        logger.info(f"⏭️  GCS bucket already exists: {bucket_name}")


def print_summary(project_id: str):
    logger.info(f"\n{'='*50}")
    logger.info("✅ Infrastructure setup complete!")
    logger.info(f"{'='*50}")
    logger.info(f"\nPub/Sub topics created:  {len(TOPICS)}")
    logger.info(f"Pub/Sub subscriptions:   {len(SUBSCRIPTIONS)}")
    logger.info(f"BigQuery tables:         {len(BQ_TABLES)}")
    logger.info(f"\nNext steps:")
    logger.info(f"  1. Store secrets: gcloud secrets create CRICBUZZ_RAPIDAPI_KEY --data-file=-")
    logger.info(f"  2. Deploy backend: gcloud builds submit --config infrastructure/cloudbuild.yaml")
    logger.info(f"  3. Deploy frontend: firebase deploy --only hosting")
    logger.info(f"\nBackend will be at: https://pavilion-backend-xxxxx-uc.a.run.app")
    logger.info(f"Demo page will be at: https://pavilion-app.web.app\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pavilion GCP infrastructure setup")
    parser.add_argument(
        "--project",
        required=True,
        help="GCP project ID (e.g. pavilion-app-123456)",
    )
    parser.add_argument(
        "--skip-pubsub", action="store_true", help="Skip Pub/Sub setup"
    )
    parser.add_argument(
        "--skip-bigquery", action="store_true", help="Skip BigQuery setup"
    )
    parser.add_argument(
        "--skip-gcs", action="store_true", help="Skip GCS bucket setup"
    )
    args = parser.parse_args()

    project_id = args.project
    logger.info(f"\n🏏 Pavilion Infrastructure Setup")
    logger.info(f"   Project: {project_id}\n")

    try:
        if not args.skip_pubsub:
            setup_pubsub(project_id)
        if not args.skip_bigquery:
            setup_bigquery(project_id)
        if not args.skip_gcs:
            setup_gcs_bucket(project_id)
        print_summary(project_id)
    except Exception as e:
        logger.error(f"\n❌ Setup failed: {e}")
        logger.error("Make sure you have run: gcloud auth application-default login")
        sys.exit(1)