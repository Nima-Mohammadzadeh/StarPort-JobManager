"""Conservative QA triage signals derived from the current proof registry.

Display-only: a badge never authorizes a production order. Never turn missing
legacy approval evidence into approval, or treat PDF modification as approval.
"""
from __future__ import annotations
from datetime import date
from customer_policy import assessment, approval

FILTERS={
    'all':'All proofs',
    'renewal':'Renewal required',
    'approval':'Approval not documented',
    'upcoming':'Due within 90 days',
    'documented':'Approval documented (within window)',
    'attention':'Needs review or verification',
}

def signal(proof, today=None):
    today=today or date.today()
    policy,due=assessment(proof,today)
    approved,evidence=approval(proof)
    documented=approved is not None  # V2.24.1: the approval date documents approval
    in_window=(due is not None and due>today)
    if policy=='Renewal required':
        bucket='renewal';label='Renewal required';tone='danger'
    elif policy=='Approval date not recorded':
        bucket='approval';label='Approval not documented';tone='warning'
    elif policy.startswith('Due within'):
        bucket='upcoming';label=policy;tone='warning'
    elif policy=='Current — approval documented':
        bucket='documented';label='Approval documented';tone='success'
    else:
        bucket='check';label=policy;tone='warning'
    return dict(bucket=bucket,label=label,tone=tone,due=due,approved=approved,
                evidence=evidence,documented=documented,in_window=in_window,
                current_documented=documented and in_window and bucket in ('documented','upcoming'))

def included(sig, selection):
    if selection in ('','all'):return True
    if selection=='attention':return not sig['current_documented'] or sig['bucket']=='upcoming'
    if selection=='documented':return sig['current_documented']
    return sig['bucket']==selection
