"""CI contract fixtures only. No model, network, database or real user text."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from apps.api.services.prompts import evaluate,fixtures,validate_schema


def main():
    results={}
    for task,suite in fixtures().items():
        validate_schema(suite['schema'])
        metrics,_,fixture_hash=evaluate(task,suite['schema'])
        results[task]={**metrics,'fixture_hash':fixture_hash}
    print(json.dumps({'mode':'offline_contracts_no_model_accuracy','tasks':results},ensure_ascii=False,indent=2))
    return 0 if all(result['passed'] for result in results.values()) else 1


if __name__=='__main__':raise SystemExit(main())
