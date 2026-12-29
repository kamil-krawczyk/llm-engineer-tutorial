---
id: 12-02-semantic-cache-rate-limiting-i-finops-tco
title: Semantic Cache, Multi-Tenant Rate Limiting i FinOps Build vs Buy TCO
difficulty: średniozaawansowany
section: Część VI — Fine-tuning, Serving GPU i Multimodalność / Voice
prerequisites:
  - 14-serving-vllm-i-finops/01-vllm-pagedattention-continuous-batching-i-load-test.md
---

# 2. Semantic Cache, Multi-Tenant Rate Limiting i FinOps Build vs Buy TCO

## Informacje o module

- **Poziom trudności:** średniozaawansowany.
- **Wymagania wstępne:** [Lekcja 1: vLLM / SGLang i load-testing](01-vllm-pagedattention-continuous-batching-i-load-test.md) oraz znajomość wektoryzacji `numpy` z Modułu 2.
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Zbudować **Semantic Cache** oparty na podobieństwie kosinusowym i czasie wygasania (TTL), który zwraca natychmiastową odpowiedź za \$0 dla powtarzalnych parafraz — bez wpadania w pułapkę fałszywych trafień.
  2. Zabezpieczyć platformę SaaS przed efektem „głośnego sąsiada” (*noisy neighbor*) za pomocą **Multi-Tenant Token Limitera**.
  3. Policzyć uczciwe **TCO Build vs Buy** (API per-token kontra własny klaster GPU 24/7 z redundancją HA) i obronić decyzję architektoniczną liczbami.

Najtańsze i najszybsze wywołanie modelu LLM to takie, którego **w ogóle nie musisz wykonywać**. W realnych systemach obsługi klienta, FAQ produktowych i wewnętrznych baz wiedzy od **20% do nawet 55% zapytań** to różne parafrazy tych samych kilkudziesięciu pytań (*„Jak zresetować hasło?”*, *„Nie pamiętam hasła do panelu”*, *„Reset hasła logowania”*). Klasyczny cache klucz-wartość (dokładny hash tekstu w Redisie) ma tu niemal zerową skuteczność — wystarczy dodatkowy znak zapytania albo odmiana rzeczownika po polsku, aby klucz był zupełnie inny.

Rozwiązaniem tego problemu jest **Semantic Cache** (w produkcji utrzymywany w **Redis Stack / Redis Vector Search** z naszego `docker-compose.yml` lub w osobnej kolekcji Qdrant), który porównuje znormalizowany wektor embeddingu pytania za pomocą **podobieństwa kosinusowego** (`macierz @ q_norm`). Połączony z **Multi-Tenant Token Limiterem** i rzetelną analizą **Build vs Buy TCO** stanowi fundament dojrzałego **FinOps dla AI**.

## 1. Semantic Cache i ochrona przed fałszywymi trafieniami

Jak działa ścieżka żądania z Semantic Cache krok po kroku?
1. Nadchodzi pytanie użytkownika (już **po** przejściu przez Guardrail i `PIIVault` — nigdy nie wrzucaj surowych danych osobowych do kluczy cache!).
2. Liczysz lekki embedding pytania (koszt rzędu `\$0,000002`, czas ~15 ms) i normalizujesz wektor do długości jednostkowej (`arr / np.linalg.norm(arr)`), dzięki czemu podobieństwo kosinusowe sprowadza się do błyskawicznego mnożenia macierzy `macierz @ q_norm`.
3. Filtrujesz wyłącznie wpisy aktywne (`wygasa_o > czas`) i pasujące do partycji bezpieczeństwa użytkownika. Jeśli najwyższy wynik `>= prog_podobienstwa` (zazwyczaj **`0,92`–`0,96`**), zwracasz odpowiedź natychmiast w **~15–25 ms za \$0** kosztu LLM. W przeciwnym razie (*cache miss*) wywołujesz router LLM i zapisujesz wynik z czasem życia **TTL** (typowo 1–24 godziny).

```mermaid
flowchart LR
    Q["Pytanie po PII Vault"] --> E["Embedding (~15 ms, ~$0.000002)"]
    E --> S{"Semantic Cache: kosinus >= 0.92 i ten sam (tenant, role)?"}
    S -->|"HIT (20-50% ruchu)"| R1["Natychmiastowa odpowiedź (~20 ms, $0)"]
    S -->|"MISS"| L["Limiter tokenów -> RAG + LLM"]
    L --> W["Zapis w cache z TTL + zwrócenie odpowiedzi"]
```

Zanim włączysz Semantic Cache na produkcji, zapamiętaj **trzy pułapki**, na których wykładają się początkujące zespoły:
1. **Fałszywe trafienia (*False Cache Hits*) przy zbyt niskim progu:** przy progu `0,80–0,85` pytania o diametralnie różnej odpowiedzi — np. *„Jaki jest limit zwrotu w planie Basic?”* oraz *„Jaki jest limit zwrotu w planie Enterprise?”* albo *„Ile kosztuje wersja 2025?”* vs *„Ile kosztuje wersja 2026?”* — potrafią mieć podobieństwo kosinusowe `0,89`! Dlatego próg zawsze kalibrujesz na własnym zbiorze ewaluacyjnym (zwykle `>= 0,92`, a dla pytań z liczbami lub datami stosujesz dodatkowo dopasowanie encji albo krótszy TTL).
2. **Wyciek uprawnień RBAC między najemcami i działami:** **nigdy** nie współdziel jednego globalnego Semantic Cache między użytkownikami o różnych uprawnieniach (Moduł 7)! Partycja/filtr w Redisie musi zawierać co najmniej `(tenant_id, frozenset(role))` — w przeciwnym razie pracownik działu wsparcia dostanie z cache poufną odpowiedź wygenerowaną 5 minut wcześniej dla dyrektora finansowego (dokładnie to przetestujemy mutacyjnie w Projekcie Flagowym w Module 17!).
3. **Niezaktualizowana wiedza (*Stale Cache*):** gdy dział prawny zmienia regulamin zwrotów w bazie RAG, stary wpis w Semantic Cache nadal odpowiadałby poprzednią regułą aż do wygaśnięcia TTL. Dlatego przy reindeksacji dokumentu stosujemy albo krótki TTL (1–6 h), albo jawną inwalidację partycji cache powiązanej z wersją indeksu (`index_version`).

## 2. Multi-Tenant Token Limiter i uczciwa kalkulacja FinOps: Build vs Buy TCO

### Ochrona przed „głośnym sąsiadem” (*Noisy Neighbor*)
W aplikacjach B2B SaaS jeden klient uruchamiający błędną pętlę skryptu wsadowego potrafi w trzy minuty wyczerpać cały firmowy limit RPM/TPM na koncie OpenAI/Anthropic (albo zapchać kolejki własnego klastra `vLLM`), powodując błędy `429` u pozostałych 50 płacących klientów. Przed warstwą routera LLM stawiasz więc **Multi-Tenant Token Limiter** (`MultiTenantTokenLimiter`), który pilnuje osobnego budżetu tokenów na każdego najemcę (`tenant_id`). W produkcji wielopodowej stan limitera trzymasz w **Redisie** (atomowy skrypt Lua lub `INCRBY` + `EXPIRE` na kluczu `rl:{tenant_id}:{godzina}`), a po przekroczeniu limitu zwracasz czytelny `HTTP 429 Too Many Requests` z nagłówkiem `Retry-After`.

### Build (`vLLM` na własnych GPU) kontra Buy (komercyjne API) — prawdziwy punkt przełamania
Na każdym spotkaniu z zarządem prędzej czy później pada pytanie: *„Płacimy za dużo za API OpenAI/Anthropic — postawmy własne GPU z `vLLM`, będzie taniej!”*. Najczęstszy błąd kalkulacji juniora to pomnożenie ceny **jednej** karty GPU przez **8 godzin** pracy biurowej dziennie.

Rzetelny model TCO (`porownaj_build_vs_buy_tco`) musi uwzględniać trzy realia produkcji:
1. **Praca 24/7 (720 godzin/miesiąc):** serwer produkcyjny musi być gotowy w nocy, w weekendy i przy nagłym skoku ruchu (chyba że akceptujesz kilkuminutowy *cold start* skalowania od zera).
2. **Minimum redundancja HA (`liczba_gpu_ha = 2`):** pojedyncza karta GPU to pojedynczy punkt awarii (SPOF) — awaria sprzętu, restart węzła albo aktualizacja sterowników CUDA całkowicie zatrzymuje produkt.
3. **Koszt utrzymania MLOps / inżynierów (Ćwiczenie 2):** własny klaster GPU wymaga monitoringu, aktualizacji `vLLM`, testów wydajnościowych i dyżurów *on-call* (co łatwo dokłada \$1 500–\$3 000/mies. ukrytego kosztu osobowego!).

Spójrz na liczby wyliczone przez `finops_engine.py` (przy przykładowym API `\$1 / \$4` za 1M tokenów, `1 000` tok wejścia + `200` tok wyjścia = `\$0,0018` za zapytanie; serwer GPU `\$1,20/h × 2 karty HA × 720 h = \$1 728/mies.`):

| Skala ruchu dziennego | Zapytania / miesiąc | Koszt API (BUY) | Koszt 2× GPU HA (BUILD) | Werdykt TCO (sam sprzęt) |
| :---: | :---: | ---: | ---: | :--- |
| **5 000 / dzień** | 150 000 | **\$270** | \$1 728 | **BUY (API)** — ponad 6× taniej |
| **32 000 / dzień** | 960 000 | **\$1 728** | \$1 728 | **Punkt przełamania** *(bez kosztu Ops!)* |
| **150 000 / dzień** | 4 500 000 | \$8 100 | **\$1 728** | **BUILD (`vLLM`)** — oszczędność > \$6 300/mies. |

> **Kiedy BUILD wygrywa mimo małego ruchu?** Są dwa ważne wyjątki od czystej tabeli kosztów: (1) twarde wymagania prywatności / brak zgody na chmurę zewnętrzną (*air-gap*, tajemnica wojskowa lub przemysłowa — to domena naszego kursu `slm-tutorial`), oraz (2) używanie własnego, silnie wyspecjalizowanego modelu po fine-tuningu LoRA z Modułu 13.

## 3. Kompletny kod i weryfikacja wszystkich trzech mechanizmów

Przeanalizuj implementację w [finops_engine.py](code/02-semantic-cache-i-finops/finops_engine.py) — zwróć uwagę na wektoryzację `macierz @ q_norm` w `numpy` (zamiast wolnej pętli `for` w Pythonie) oraz użycie `time.monotonic()` jako domyślnego zegara (odpornego na skoki czasu systemowego NTP) z możliwością wstrzyknięcia `teraz` w deterministycznych testach jednostkowych:

```python
# plik: 02-semantic-cache-i-finops/finops_engine.py
"""Semantic Cache (kosinus + TTL), Multi-Tenant Token Limiter i kalkulator TCO Build vs Buy."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class WpisCache:
    wektor: NDArray[np.float32]
    odpowiedz: str
    wygasa_o: float


@dataclass(slots=True)
class SemanticCache:
    """Semantyczny cache (wzorzec Redis Vector Search) zwracający odpowiedź za $0 przy trafieniu."""

    prog_podobienstwa: float = 0.92
    ttl_sekundy: float = 3600.0
    _wpisy: list[WpisCache] = field(default_factory=list)

    def zapisz(self, wektor: list[float], odpowiedz: str, *, teraz: float | None = None) -> None:
        arr = np.asarray(wektor, dtype=np.float32)
        norma = float(np.linalg.norm(arr))
        if norma == 0.0:
            raise ValueError("Wektor embeddingu nie może być zerowy.")
        znormalizowany = arr / norma
        czas = time.monotonic() if teraz is None else teraz
        self._wpisy.append(
            WpisCache(wektor=znormalizowany, odpowiedz=odpowiedz, wygasa_o=czas + self.ttl_sekundy)
        )

    def szukaj(self, wektor_zapytania: list[float], *, teraz: float | None = None) -> str | None:
        """Zwraca odpowiedź z cache, jeśli kosinus >= prog_podobienstwa i wpis nie wygasł."""
        czas = time.monotonic() if teraz is None else teraz
        aktywne = [w for w in self._wpisy if w.wygasa_o > czas]
        if not aktywne:
            return None

        q = np.asarray(wektor_zapytania, dtype=np.float32)
        norma_q = float(np.linalg.norm(q))
        if norma_q == 0.0:
            return None
        q_norm = q / norma_q

        macierz = np.stack([w.wektor for w in aktywne])
        podobienstwa = macierz @ q_norm
        najlepszy_idx = int(np.argmax(podobienstwa))
        if float(podobienstwa[najlepszy_idx]) >= self.prog_podobienstwa:
            return aktywne[najlepszy_idx].odpowiedz
        return None


@dataclass(slots=True)
class MultiTenantTokenLimiter:
    """Budżet tokenów per najemca (tenant) w oknie rozliczeniowym — ochrona przed noisy neighbor."""

    limit_tokenow_na_tenanta: int
    _zuzycie: dict[str, int] = field(default_factory=dict)

    def zarezerwuj(self, tenant_id: str, tokeny: int) -> bool:
        aktualne = self._zuzycie.get(tenant_id, 0)
        if aktualne + tokeny > self.limit_tokenow_na_tenanta:
            return False
        self._zuzycie[tenant_id] = aktualne + tokeny
        return True

    def pozostalo(self, tenant_id: str) -> int:
        return max(0, self.limit_tokenow_na_tenanta - self._zuzycie.get(tenant_id, 0))


@dataclass(frozen=True, slots=True)
class PorownanieTCO:
    koszt_api_mies_usd: float
    koszt_gpu_mies_usd: float
    rekomendacja: str


def porownaj_build_vs_buy_tco(
    *,
    zapytan_dziennie: int,
    sr_tokenow_in: int,
    sr_tokenow_out: int,
    cena_api_in_1m: float,
    cena_api_out_1m: float,
    koszt_1_gpu_godzina_usd: float,
    liczba_gpu_ha: int = 2,
) -> PorownanieTCO:
    """Porównuje miesięczny koszt API per-token z własnym klastrem GPU 24/7 (z redundancją HA)."""
    koszt_1_req = (
        (sr_tokenow_in / 1_000_000) * cena_api_in_1m
        + (sr_tokenow_out / 1_000_000) * cena_api_out_1m
    )
    koszt_api_mies = round(zapytan_dziennie * 30 * koszt_1_req, 2)
    koszt_gpu_mies = round(liczba_gpu_ha * koszt_1_gpu_godzina_usd * 24 * 30, 2)
    rekomendacja = "BUILD (własne vLLM/GPU)" if koszt_gpu_mies < koszt_api_mies else "BUY (API)"
    return PorownanieTCO(
        koszt_api_mies_usd=koszt_api_mies,
        koszt_gpu_mies_usd=koszt_gpu_mies,
        rekomendacja=rekomendacja,
    )
```

## 3. Weryfikacja wszystkich trzech mechanizmów

Testy w [test_finops_engine.py](code/02-semantic-cache-i-finops/test_finops_engine.py) sprawdzają trafienie bliskiej parafrazy, odrzucenie obcego pytania, wygasanie TTL, izolację budżetów najemców oraz punkt przełamania Build vs Buy.

```python
# plik: 02-semantic-cache-i-finops/test_finops_engine.py
"""Testy Semantic Cache, Multi-Tenant Token Limitera oraz kalkulatora FinOps TCO."""

from __future__ import annotations

from finops_engine import MultiTenantTokenLimiter, SemanticCache, porownaj_build_vs_buy_tco


def test_semantic_cache_trafia_parafraze_odrzuca_inne_pytanie_i_respektuje_ttl() -> None:
    cache = SemanticCache(prog_podobienstwa=0.92, ttl_sekundy=60.0)
    cache.zapisz([1.0, 0.0, 0.0], "Zwrot trwa 14 dni.", teraz=100.0)

    # Bliska parafraza (kosinus ~0.995 >= 0.92) -> HIT za $0
    assert cache.szukaj([0.99, 0.1, 0.0], teraz=120.0) == "Zwrot trwa 14 dni."

    # Inne pytanie (kosinus 0.0 < 0.92) -> MISS (brak fałszywego trafienia!)
    assert cache.szukaj([0.0, 1.0, 0.0], teraz=120.0) is None

    # Po wygaśnięciu TTL (161.0 > 160.0) -> MISS
    assert cache.szukaj([1.0, 0.0, 0.0], teraz=161.0) is None


def test_multi_tenant_limiter_izoluje_budzety_najemcow() -> None:
    limiter = MultiTenantTokenLimiter(limit_tokenow_na_tenanta=1_000)
    assert limiter.zarezerwuj("firma_a", 700) is True
    assert limiter.zarezerwuj("firma_a", 400) is False  # przekracza 1000
    assert limiter.pozostalo("firma_a") == 300
    # Inny najemca ma własny, nienaruszony budżet!
    assert limiter.zarezerwuj("firma_b", 900) is True


def test_finops_build_vs_buy_rekomenduje_api_dla_malego_ruchu_i_gpu_dla_duzego() -> None:
    maly_ruch = porownaj_build_vs_buy_tco(
        zapytan_dziennie=5_000,
        sr_tokenow_in=1_000,
        sr_tokenow_out=200,
        cena_api_in_1m=1.0,
        cena_api_out_1m=4.0,
        koszt_1_gpu_godzina_usd=1.20,
        liczba_gpu_ha=2,
    )
    assert maly_ruch.rekomendacja == "BUY (API)"
    assert maly_ruch.koszt_api_mies_usd < maly_ruch.koszt_gpu_mies_usd

    duzy_ruch = porownaj_build_vs_buy_tco(
        zapytan_dziennie=150_000,
        sr_tokenow_in=1_000,
        sr_tokenow_out=200,
        cena_api_in_1m=1.0,
        cena_api_out_1m=4.0,
        koszt_1_gpu_godzina_usd=1.20,
        liczba_gpu_ha=2,
    )
    assert duzy_ruch.rekomendacja == "BUILD (własne vLLM/GPU)"
    assert duzy_ruch.koszt_gpu_mies_usd < duzy_ruch.koszt_api_mies_usd
```

### Co weryfikują testy jednostkowe

- `test_semantic_cache_trafia_parafraze_odrzuca_inne_pytanie_i_respektuje_ttl` sprawdza wszystkie trzy stany cache: trafienie bliskiej parafrazy (`kosinus ≈ 0,995 >= 0,92`), odrzucenie ortogonalnego pytania (`kosinus = 0,0`) oraz automatyczne wygaśnięcie wpisu po upływie 60 sekund TTL.
- `test_multi_tenant_limiter_izoluje_budzety_najemcow` potwierdza, że wyczerpanie puli najemcy `firma_a` (`700 + 400 > 1000`) w żaden sposób nie blokuje najemcy `firma_b`.
- `test_finops_build_vs_buy_rekomenduje_api_dla_malego_ruchu_i_gpu_dla_duzego` weryfikuje przejście z rekomendacji `BUY (API)` przy 5 000 zapytań/dzień na `BUILD (własne vLLM/GPU)` przy 150 000 zapytań/dzień.

## Ćwiczenia

1. **Partycjonowanie Semantic Cache pod RBAC:** Zmodyfikuj `WpisCache`, `zapisz` i `szukaj` tak, aby każdy wpis przechowywał `tenant_id: str` oraz `role: frozenset[str]`, a `szukaj` porównywało wyłącznie wpisy należące do tej samej pary `(tenant_id, role)`.
2. **Ukryty koszt inżynierski w TCO:** Do kalkulatora `porownaj_build_vs_buy_tco` dodaj parametr `koszt_utrzymania_ops_mies_usd: float = 1500.0` (czas zespołu DevOps/MLOps na aktualizacje, monitoring i dyżury on-call klastra GPU). Sprawdź, jak przesunie się punkt opłacalności między API a własnym `vLLM`.
3. **Wpływ Semantic Cache i Prompt Caching na decyzję Build vs Buy:** Jeśli wdrożysz wcześniej Semantic Cache (35% hit rate za \$0) oraz Prompt Caching (obniżający koszt tokenów wejściowych o 70%), jak wpłynie to na rachunek API przy 150 000 zapytań dziennie?

<details><summary>Rozwiązania referencyjne</summary>

1. **Izolacja RBAC w Semantic Cache:** Dodaj `tenant_id: str` i `role: frozenset[str]` do `WpisCache` oraz filtr `aktywne = [w for w in self._wpisy if w.wygasa_o > czas and w.tenant_id == tenant_id and w.role == role]` w `szukaj` (w Redis Stack realizuje się to jednym filtrem tagowym `@tenant_id:{acme} @roles_hash:{...}` przed wyszukiwaniem KNN).
2. **Przesunięcie progu opłacalności z kosztem MLOps:** Stały koszt klastra HA rośnie z `\$1 728` do `\$3 228/miesiąc` — punkt przełamania przesuwa się z ok. **32 000** na ok. **60 000 zapytań dziennie**. Właśnie ten ukryty koszt utrzymania sprawia, że większość średnich firm świadomie zostaje na API do momentu osiągnięcia dużej, stabilnej skali.
3. **Optymalizacja API przed budową własnego klastra:** Przy 35% trafień w Semantic Cache tylko 65% ruchu dociera do API (`97 500` zapytań/dzień), a Prompt Caching tnie koszt wejścia z `\$1,00` do ok. `\$0,30/1M` — łączny koszt 1 zapytania spada z `\$0,0018` do `\$0,0011`, a miesięczny rachunek API przy 150 000 zapytań/dzień spada z `\$8 100` do ok. **`\$3 218/mies.`**, czyli prawie dokładnie zrównuje się z kosztem klastra GPU wraz z MLOps! Wniosek FinOps: **zawsze najpierw optymalizuj cache i routing na API, zanim kupisz serwery GPU**.

</details>

## Ściągawka

| Narzędzie FinOps | Co daje | Główna pułapka |
| :--- | :--- | :--- |
| **Semantic Cache** | Odpowiedź za \$0 w ~20 ms dla 20–55% parafraz | Zbyt niski próg (`< 0,92`), brak izolacji `(tenant_id, role)` lub brak inwalidacji przy zmianie dokumentów |
| **Multi-Tenant Limiter** | Ochrona limitów RPM/TPM przed 1 najemcą (*noisy neighbor*) | Brak resetu okna czasowego (w produkcji używaj atomowego `INCRBY` + `EXPIRE` w Redisie) |
| **Analiza Build vs Buy** | Świadomy wybór API vs własny klaster `vLLM` | Pominięcie pracy 24/7, redundancji HA (2× GPU) i kosztów MLOps |

## Podsumowanie

1. **Semantic Cache** z wysokim progiem kosinusowym (`>= 0,92`), TTL i ścisłym partycjonowaniem per `(tenant_id, role)` potrafi obniżyć rachunki za powtarzalne pytania o 20–55% przy natychmiastowej latencji ~20 ms.
2. **Multi-Tenant Token Limiter** chroni całą platformę przed jednym nadaktywnym klientem zjadającym budżet tokenowy pozostałych najemców.
3. Rzetelna kalkulacja **Build vs Buy TCO** musi uwzględniać pracę 24/7, redundancję HA oraz koszt utrzymania MLOps — a w praktyce przed decyzją o własnym GPU zawsze najpierw wdrażamy Semantic Cache, Prompt Caching i routing modeli.

---

**Poprzednia lekcja:** [1. vLLM / SGLang pod spodem: PagedAttention, Continuous Batching i load-testing](01-vllm-pagedattention-continuous-batching-i-load-test.md) · **Następny moduł:** [Moduł 15: Chmura Enterprise (Bedrock / Vertex / Azure), AI Gateway i Produkcyjny Deployment](../15-cloud-ai-gateway-i-deployment/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
