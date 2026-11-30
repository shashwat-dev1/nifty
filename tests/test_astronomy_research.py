from datetime import date,timedelta
import numpy as np
import pytest
from astronomy_research import separation,market_features

def test_aspects_wrap_at_zero():
    assert separation(359,1)==2 and separation(10,190)==180

def test_market_features_ignore_current_and_future_closes():
    today=date(2024,2,1);history=[(today-timedelta(days=30-i),100+i) for i in range(30)]
    a=market_features(today,131,history)
    b=market_features(today,131,history+[(today,99999),(today+timedelta(days=1),1)])
    assert a==b and a['known opening gap']==131/129-1

def test_missing_history_is_not_filled():
    with pytest.raises(ValueError,match='Insufficient'):market_features(date(2024,1,1),100,[])
