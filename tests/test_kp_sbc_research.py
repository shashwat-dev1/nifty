import numpy as np
from kp_sbc_research import select_variant,select_threshold,metrics

def test_model_selection_uses_validation_logloss():
    a=[{'validation':{'log_loss':.7}},{'validation':{'log_loss':.6}}]
    assert select_variant(a)==1

def test_no_seventy_percent_rule_is_fabricated():
    p=np.full(100,.8);y=np.array([0,1]*50)
    threshold,review=select_threshold(y,p)
    assert threshold is None and not any(r['eligible'] for r in review)

def test_selective_support_requires_separate_episodes():
    p=np.array([.8]*40+[.5]*60);y=np.ones(100)
    assert select_threshold(y,p)[0] is None

def test_accuracy_is_recalculated_from_prediction_probabilities():
    result=metrics(np.array([0,0,1,1]),np.array([.1,.8,.7,.9]))
    assert result['accuracy']==.75 and result['confusion_matrix_down_up']==[[1,1],[0,2]]
