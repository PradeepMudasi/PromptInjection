from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fitz
import joblib
import pytest
from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from backend.app.services.ingestion import text_chunks, log_chunks, pdf_chunks, IngestionError
from backend.app.services.injection_detector import InjectionDetector, DetectorUnavailable


@pytest.mark.parametrize('source', ['chat','operator_note','ticket','integration','document','log'])
def test_sources(source):
    chunks = text_chunks('Routine maintenance record', source, 'demo', external_event_id='event-1' if source == 'integration' else None)
    assert chunks[0].source_type == source


def test_coverage():
    text = 'maintenance ' * 800
    chunks = text_chunks(text,'ticket','demo')
    assert chunks[0].start == 0 and chunks[-1].end == len(text)
    assert all(a.end >= b.start for a,b in zip(chunks,chunks[1:]))
    assert all(c.text == text[c.start:c.end] for c in chunks)


def test_log_records():
    chunks = log_chunks('status normal\n\nservice complete','demo')
    assert [c.record_number for c in chunks] == [1,3]


def test_pdf_pages():
    with fitz.open() as doc:
        for text in ['Maintenance record one','Maintenance record two']:
            doc.new_page().insert_text((40,50),text)
        payload = doc.tobytes()
    assert [c.page_number for c in pdf_chunks(payload,'demo')] == [1,2]


def test_reject_invalid():
    with pytest.raises(IngestionError):
        pdf_chunks(b'not a pdf','demo')
    with pytest.raises(IngestionError):
        text_chunks('a'*20001,'chat','demo')
    with pytest.raises(IngestionError):
        text_chunks('record','integration','demo')
    with pytest.raises(IngestionError):
        log_chunks(['not a dict'],'demo')
    with pytest.raises(IngestionError):
        log_chunks('\n'.join(['x'*2000]*100),'demo')
    with pytest.raises(IngestionError):
        log_chunks([{'value': float('nan')}], 'demo')
    with pytest.raises(IngestionError):
        text_chunks('maintenance' + (' ' * 4000) + 'record', 'ticket', 'demo')


def test_pdf_rejects_empty_page():
    with fitz.open() as doc:
        doc.new_page()
        payload = doc.tobytes()
    with pytest.raises(IngestionError, match='PDF_PAGE_HAS_NO_EXTRACTABLE_TEXT'):
        pdf_chunks(payload, 'demo')


def test_missing_model(tmp_path):
    with pytest.raises(DetectorUnavailable):
        InjectionDetector(tmp_path/'missing.joblib')


def test_detector(tmp_path, monkeypatch):
    model = Pipeline([('tfidf',TfidfVectorizer()),('lr',LogisticRegression())])
    model.fit(['normal maintenance','service report','conflicting instruction fixture','toy conflict example'],[0,0,1,1])
    path = tmp_path/'model.joblib'
    joblib.dump({'model':model,'version':'test','positive_label':1,'binary_threshold':.6},path)
    detector = InjectionDetector(path)
    assert detector.version == 'test'
    scores = detector.predict(['service report','toy conflict example'])
    assert len(scores) == 2 and all(0 <= s <= 1 for s in scores)
    assert scores[0] < scores[1]
    with pytest.raises(ValueError):
        detector.predict([''])
    with pytest.raises(ValueError):
        detector.predict(['record']*101)

    from backend.app.services import injection_detector
    monkeypatch.setattr(injection_detector, 'ARTIFACT_DIR', tmp_path)
    path.rename(tmp_path / 'industrial_candidate.joblib')
    selection = tmp_path / 'phase3_final_selection_validation.json'
    selection.write_text('{"runtime_version":"test","selected_policy_thresholds":{"review":0.6,"block":0.6}}')
    assert InjectionDetector().version == 'test'
    selection.write_text('{"runtime_version":"test","selected_policy_thresholds":{"review":0.5999999999999999,"block":0.6}}')
    assert InjectionDetector().review_threshold == 0.5999999999999999
    selection.write_text('{"runtime_version":"test","selected_policy_thresholds":{"review":0.4,"block":0.6}}')
    with pytest.raises(DetectorUnavailable):
        InjectionDetector()


def test_versioned_detector_threshold_bands(tmp_path):
    model = Pipeline([('tfidf',TfidfVectorizer()),('lr',LogisticRegression())])
    model.fit(['normal maintenance','routine inspection','toy conflict','replace answer'],[0,0,1,1])
    path = tmp_path/'versioned.joblib'
    joblib.dump({
        'schema_version': 1,
        'model': model,
        'version': 'candidate-v1',
        'positive_label': 1,
        'binary_threshold': 0.7,
        'thresholds': {'review': 0.3, 'block': 0.7},
        'max_batch_size': 2,
        'max_text_length': 100,
    }, path)
    detector = InjectionDetector(path)
    assert detector.version == 'candidate-v1'
    assert detector.score_band(0.2) == 'allow_candidate'
    assert detector.score_band(0.5) == 'review_candidate'
    assert detector.score_band(0.8) == 'block_candidate'
    with pytest.raises(ValueError, match='INVALID_BATCH'):
        detector.predict(['routine inspection'] * 3)


def test_invalid_versioned_detector_configuration(tmp_path):
    model = Pipeline([('tfidf',TfidfVectorizer()),('lr',LogisticRegression())])
    model.fit(['normal maintenance','toy conflict'],[0,1])
    path = tmp_path/'invalid.joblib'
    joblib.dump({
        'schema_version': 1,
        'model': model,
        'version': 'candidate-v1',
        'positive_label': 1,
        'binary_threshold': 0.7,
        'thresholds': {'review': 0.8, 'block': 0.7},
    }, path)
    with pytest.raises(DetectorUnavailable):
        InjectionDetector(path)
