import numpy as np
from sbc_pattern_search import subsets,episodes,select_rules

def test_all_nine_graha_subsets():
    s=subsets();assert len(s)==511 and len(set(s))==511
    assert sum(len(x)==1 for x in s)==9
    assert sum(len(x)==2 for x in s)==36
    assert sum(len(x)==9 for x in s)==1

def test_repeated_transit_run_is_one_episode():
    assert episodes(list(range(100)))==1
    assert episodes([1,2,3,7,8,12])==3

def test_later_labels_do_not_select_rules():
    # Synthetic isolation fixture, not market evidence.
    f=[tuple((i%2,) for _ in range(9)) for i in range(150)]
    y=np.array([int(i%2==0) for i in range(150)])
    train=np.arange(100);validation=np.arange(100,140)
    a,_=select_rules(f,y,train,validation)
    assert a
    y[140:]=1-y[140:]
    b,_=select_rules(f,y,train,validation)
    assert a==b
