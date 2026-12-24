import json
import pytest
from app.errors import ApiError
from app.service import fetch_and_parse

URL = 'https://www.linkedin.com/posts/author_demo-activity-7538684499467935745-info'

def post(**extra):
    return {'@type':'SocialMediaPosting','@id':URL,'articleBody':'Ambassador #AI',
            'datePublished':'2026-12-20T01:00:00Z',
            'interactionStatistic':[
                {'interactionType':'https://schema.org/LikeAction','userInteractionCount':0},
                {'interactionType':'http://schema.org/CommentAction','userInteractionCount':4}
            ],**extra}

def inspect(*nodes):
    page='<script type="application/ld+json">'+json.dumps(list(nodes))+'</script>'
    return fetch_and_parse(URL,lambda p,u:(page,u))

def test_linkedin_jsonld_uses_only_counters_attached_to_matching_post():
    result=inspect(post(comment=[{'@type':'Comment','text':'comment','interactionStatistic':[
        {'interactionType':'https://schema.org/LikeAction','userInteractionCount':999}]}]),
        post(**{'@id':URL.replace('7538684499467935745','7538684499467935999')}))
    assert result['content']=='Ambassador #AI'
    assert result['metrics']=={'reactions':0,'comments':4,'shares':None,'views':None}
    assert result['published_at']=='2026-12-20T01:00:00Z'

@pytest.mark.parametrize('changes',[
    {'@id':URL.replace('7538684499467935745','7538684499467935999')},
    {'@id':'https://example.org/posts/demo-activity-7538684499467935745-info'},
    {'@id':'#post','url':URL},
    {'@type':'Comment'},
])
def test_linkedin_jsonld_rejects_navigation_or_wrong_post_identity(changes):
    with pytest.raises(ApiError):
        inspect(post(**changes))

def test_linkedin_jsonld_missing_and_share_zero_are_distinct():
    result=inspect(post(interactionStatistic=[
        {'interactionType':{'@type':'https://schema.org/ShareAction'},'userInteractionCount':0},
        {'interactionType':'https://schema.org/FollowAction','userInteractionCount':99}]))
    assert result['metrics']=={'reactions':None,'comments':None,'shares':0,'views':None}

@pytest.mark.parametrize('valid', [True,False])
def test_ugcpost_alias_requires_canonical_and_og_and_jsonld_agreement(valid):
    ugc=URL.replace('activity-7538684499467935745','ugcPost-7538684499467935000')
    canonical=URL
    og=canonical if valid else canonical.replace('7538684499467935745','7538684499467935999')
    page='<link rel="canonical" href="'+canonical+'"><meta property="og:url" content="'+og+'">'
    page+='<script type="application/ld+json">'+json.dumps(post())+'</script>'
    if valid:
        result=fetch_and_parse(ugc,lambda p,u:(page,u))
        assert result['metrics']['comments']==4
        assert result['meta']['identity']['objects']['ugcpost']==['7538684499467935000']
        assert result['meta']['identity']['objects']['activity']==['7538684499467935745']
    else:
        with pytest.raises(ApiError):fetch_and_parse(ugc,lambda p,u:(page,u))
