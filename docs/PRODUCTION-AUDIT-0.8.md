# 0.8 production audit

Scope: all top-level production Python modules, source HTML/JS/CSS, provider paths, request transport, scoring, proof export, evaluator and prior audit inventories. Test fixtures and unit test doubles are not production results.

No production TODO/NotImplemented stub was found in the current module scan. Fixed score weights, endpoint templates and bounded budgets are intentional implementation, not canned identity results. Synthetic rosters are loaded only through explicitly synthetic/offline paths; live scans do not receive evaluator truth.

Repairs from observed failures: retained post/article evidence; bound executed reader records to published links; suppressed commenter/navigation and third-party mention pivots; added persistent host cooldowns; corrected selected-run state; redesigned findings/source inspection; added typed edge observations; preserved partial graphs on worker error.

## Exception inventory

The rows below identify the actual function and handling. Transport/parser errors become explicit access/unknown outcomes where available. Invalid optional structured claims and URLs are rejected without adding ownership evidence; they do not establish absence. Cancellation is not shipped. Worker exceptions now retain prior observations.

| Module | Function | Line | Exception | Handling |
|---|---|---:|---|---|
| cli.py | main | 116 | (ValueError, PermissionError, OSError, KeyError) | print(f'unincognito: {exc}', file=sys.stderr); return 2 |
| engine.py | add | 61 | (ValueError, TypeError) | return None |
| engine.py | record_indexed_page | 158 | (ValueError, TypeError, KeyError) | return |
| engine.py | async_read_evidence_pages | 239 | (ValueError, TypeError) | continue |
| engine.py | async_keybase_proofs | 416 | (ValueError, TypeError, KeyError) | self.failures.append(dict(mechanism='proof', source_url=sr.url, reason=str(exc))) |
| engine.py | add_page_links | 461 | (ValueError, TypeError) | continue |
| net.py | run_sync | 28 | RuntimeError | return asyncio.run(coroutine) |
| net.py | json | 59 | (ValueError, TypeError) | self.state, self.note = ('malformed', 'Response is not valid JSON'); return None |
| net.py | cached | 162 | (OSError, ValueError, KeyError, TypeError) | return Response(url, 0, '', {}, now(), 'unknown', f'Corrupt receipt: {type(exc).__name__}') |
| net.py | async_get | 206 | (ValueError, TypeError) | age = float('inf') |
| net.py | async_get | 218 | (ValueError, OSError) | return self.log(Response(url, 0, '', {}, now(), 'blocked', str(exc))) |
| net.py | async_get | 294 | (httpx.HTTPError, OSError, TimeoutError) | result = Response(url, 0, '', {}, now(), 'unavailable', type(exc).__name__) |
| net.py | async_get | 307 | (ValueError, TypeError, OverflowError) | result.note = 'Malformed rate-limit header; bounded exponential backoff applied' |
| proofs.py | verify_binding | 71 | (KeyError, TypeError, InvalidSignature, msgpack.UnpackException) | raise ValueError(f'Invalid or unsupported proof: {type(exc).__name__}') from exc |
| providers.py | handle_endtag | 93 | (ValueError, TypeError, AttributeError, RecursionError) | pass |
| providers.py | async_profile_content | 175 | (ValueError, UnicodeError) | readme.state, readme.note = ('malformed', 'Profile README is not valid base64 UTF-8') |
| providers.py | async_profile_content | 182 | ValueError | continue |
| providers.py | async_profile | 312 | (ValueError, AssertionError) | r.state = 'malformed'; return page |
| providers.py | async_steam_profile | 330 | (ET.ParseError, ValueError) | response.state, response.note = ('unknown', 'Public Steam response is not profile XML; HTML fallback'); return None |
| providers.py | async_federated_profile | 376 | (ValueError, TypeError) | valid = False |
| providers.py | async_federated_profile | 391 | (ValueError, TypeError) | pass |
| providers.py | async_federated_profile | 402 | (ValueError, TypeError) | pass |
| providers.py | async_discord_profile | 442 | ValueError | response.state, response.note = ('malformed', str(exc)); return Page(url, response) |
| providers.py | groq_results | 494 | (ValueError, KeyError, IndexError, TypeError) | pass |
| providers.py | groq_results | 508 | (ValueError, TypeError) | pass |
| public_reader.py | public_url | 22 | ValueError | pass |
| public_reader.py | public_url | 25 | (ValueError, TypeError, AttributeError) | return None |
| public_reader.py | page_records | 46 | (KeyError, IndexError, TypeError) | return [] |
| public_reader.py | page_records | 58 | (ValueError, TypeError, KeyError, AttributeError) | continue |
| server.py | worker | 126 | Exception | with lock:;     result = dict(jobs[run_id]); result.update(state='error', subject_id=subject_id, error=str(exc), stage='Stopped after an error; collected observations retained') |
| server.py | do_POST | 137 | (ValueError, TypeError, KeyError, PermissionError) | return self.send(400, {'error': str(exc)}) |
| server.py | serve | 144 | KeyboardInterrupt | pass |
| structured.py | is_current | 36 | ValueError | return False |
| structured.py | profile_claims | 64 | (ValueError, TypeError) | continue |

## Coverage and practical limits

Public GitHub/GitLab and supported Keybase/proof/domain paths, HTML/structured profile links, public Steam XML and compatible federated fields are implemented. Discord/Xbox require owner-issued credentials and are not claimed live-verified without them. General HTML parsing cannot reveal data omitted by public pages. Provider-assisted post reading is bounded and currently selected for attributable LinkedIn posts; indexed article/document retention is broader than fetched-body coverage. Medium byline/self-link gates are heuristics and can miss valid links. No comprehensive-account or calibrated-accuracy claim is made.

Regression evidence: test_core, test_audit, test_engine_v2, test_discovery_leads, test_indexed_evidence, test_public_reader, test_readiness, test_partial_failure, test_profile_facts, test_xbox_lookup and installed package checks. Each suite covers its own behavior, not universal source coverage.