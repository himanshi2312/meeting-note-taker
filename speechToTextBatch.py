from sarvamai import SarvamAI
import os
import sys
from dotenv import load_dotenv
load_dotenv()


def main():
    if len(sys.argv) < 2:
        print(
            "Usage: python speechToTextBatch.py <audio1> [audio2 ...]",
            file=sys.stderr,
        )
        sys.exit(1)
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("Set SARVAM_API_KEY in your environment.", file=sys.stderr)
        sys.exit(1)
    client = SarvamAI(api_subscription_key=key)

    # Create batch job — change mode as needed
    job = client.speech_to_text_job.create_job(
        model="saaras:v3",
        mode="codemix",
        language_code="en-IN",
        with_diarization=True,
        num_speakers=2
    )

    audio_paths = [os.path.abspath(p) for p in sys.argv[1:]]
    for p in audio_paths:
        if not os.path.isfile(p):
            print(f"Not a file: {p}", file=sys.stderr)
            sys.exit(1)
    job.upload_files(file_paths=audio_paths)
    job.start()

    # Wait for completion
    job.wait_until_complete()

    # Check file-level results
    file_results = job.get_file_results()

    print(f"\nSuccessful: {len(file_results['successful'])}")
    for f in file_results['successful']:
        print(f"  ✓ {f['file_name']}")

    print(f"\nFailed: {len(file_results['failed'])}")
    for f in file_results['failed']:
        print(f"  ✗ {f['file_name']}: {f['error_message']}")

    # Download outputs for successful files
    if file_results['successful']:
        job.download_outputs(output_dir="./output")
        print(
            f"\nDownloaded {len(file_results['successful'])} file(s) to: ./output")


if __name__ == "__main__":
    main()
