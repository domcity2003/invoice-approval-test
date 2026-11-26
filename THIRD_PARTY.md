# Open source and references

The matching policy, review application, fixtures, and experiment code were written for this project. Existing open-source libraries supply validation, HTTP handling, and testing.

| Dependency | Use | Upstream license |
| --- | --- | --- |
| [FastAPI](https://github.com/fastapi/fastapi) | Local API and static files | MIT |
| [Pydantic](https://github.com/pydantic/pydantic) | Record and explanation validation | MIT |
| [Uvicorn](https://github.com/encode/uvicorn) | Local ASGI server | BSD-3-Clause |
| [HTTPX](https://github.com/encode/httpx) | Optional model requests and in-memory API tests | BSD-3-Clause |
| [pytest](https://github.com/pytest-dev/pytest) | Financial, persistence, and API tests | MIT |

Direct dependency licenses were checked against the installed distribution metadata on November 26, 2026. Transitive dependencies retain their own notices. Third-party library source and distributions are not vendored into this repository. Prettier was used to format web assets; it is not required to run the app. Quantity invariants use a bounded exhaustive test, with no property-testing library dependency.

## Domain and design references

- [NetSuite three-way match exception criteria](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_4096471509.html) describes bill/order/receipt checks and tolerance settings. It informed the coverage review. The project policy is independently specified and considerably smaller.
- [Invoice Reconciliation Engine](https://github.com/kingsleyonoh/invoice-reconciliation-engine) is prior art for matching and approval routing. Its repository identifies an AGPL-3.0 license. No source code from that repository was copied here.
- [AWS procure-to-pay sample](https://github.com/aws-samples/sample-multi-agent-procure-to-pay) was found through a separate GitHub repository search. Its README describes synthetic procurement data and a full ERP/agent workflow. The useful takeaway was to keep the records connected across stages; deploying its broader architecture would exceed this project's scope. No code or dataset was copied from it.
- [FinanceBench](https://github.com/patronus-ai/financebench) is a financial QA benchmark with evidence-linked answers. It informed the explanation-scoring approach. Its dataset and published scores are not used as invoice-review results.
- [FastAPI testing documentation](https://fastapi.tiangolo.com/tutorial/testing/) informed the in-process API tests. A separate memory-only event loop is available for the socket-restricted Windows build environment; it does not provide network access.

References reviewed November 26, 2026. The GitHub search found comparable work; the public documentation review identified concrete domain checks and API test patterns. These are design inputs, not evidence of this application's reliability.
