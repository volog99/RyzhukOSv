#!/usr/bin/env python3
"""Validazione DOCUMENTALE senza rete/API; non testa nuovi componenti AI."""
from pathlib import Path
import json
from jsonschema import Draft202012Validator
ROOT=Path(__file__).parent
schemas=sorted(ROOT.glob('*.schema.json'))
assert len(schemas)==9, f'Attesi 9 schemi, trovati {len(schemas)}'
passed=0
for schema_path in schemas:
    schema=json.loads(schema_path.read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    example_path=ROOT/schema_path.name.replace('.schema.json','.example.json')
    example=json.loads(example_path.read_text(encoding='utf-8'))
    validator=Draft202012Validator(schema)
    validator.validate(example)
    # Negativo: assenza di identificativo del progetto deve fallire
    corrupt={k:v for k,v in example.items() if k!='project_id'}
    assert not validator.is_valid(corrupt), f'Negativo non bloccato: {schema_path.name}'
    passed+=1
from copy import deepcopy
# Casi di coerenza di stato specifici della progettazione.
bad_states=[
 ('008_thoughtbridge','status','verified'),
 ('011_skillfoundry','state','active'),
 ('012_failurevaccine','state','verified'),
 ('014_disputelab','status','supported'),
 ('015_cleanroom','state','observing'),
 ('016_verification','status','complete'),
]
for key,k,v in bad_states:
    d=json.loads((ROOT/(key+'.example.json')).read_text(encoding='utf-8'))
    s=json.loads((ROOT/(key+'.schema.json')).read_text(encoding='utf-8'))
    d[k]=v
    assert not Draft202012Validator(s).is_valid(d), f'Stato vietato non bloccato: {key}'
print(f'OK — {passed} schemi validi + {passed} esempi validi + {passed} casi negativi di struttura rifiutati + {len(bad_states)} casi negativi di stato rifiutati')
print('NOTA: non si tratta di test di implementazione; molte regole semantiche richiederanno un motore runtime.')