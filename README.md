# Transcription locale distribuable

Cette image transcrit localement des fichiers audio, des vidéos, des dossiers de morceaux et des URL avec faster-whisper sur CPU. Elle regroupe les vidéos auto-découpées, attribue optionnellement les locuteurs avec resemblyzer et produit des rendus relisibles.

Code source : https://github.com/cybergraphe-fr/transcription (licence MIT). Image prête à l'emploi : `registry.cybergraphe.fr/transcription:1.0.3`. Guide pas à pas pour un nouvel utilisateur : `TUTORIEL.md`. L'installation ne touche rien d'existant sur votre machine : voir la partie 2 du tutoriel.

## Prérequis

Il faut Docker, une machine amd64 et idéalement 10 Go de RAM pour `large-v3`. Le premier lancement télécharge environ 3 Go de modèle dans le volume de cache. Le traitement est CPU et aucun modèle Whisper n'est embarqué dans l'image.

Sur 12 cœurs avec `large-v3` en `int8`, comptez 2 à 3 fois la durée de l’audio. En production, le 26 décembre 2026, 34 minutes d’audio ont demandé 87 minutes de reconnaissance et 7 minutes d’attribution des voix.

## Installation en trois commandes

```sh
mkdir -p transcriptions
docker pull registry.cybergraphe.fr/transcription:1.0.3
docker volume create cybergraphe-transcription-cache
```

## Exemples

```sh
docker run --rm -v "$PWD:/in:ro" -v "$PWD/transcriptions:/out" -v cybergraphe-transcription-cache:/cache registry.cybergraphe.fr/transcription:1.0.3 /in/reunion.m4a
docker run --rm -v "$PWD:/in:ro" -v "$PWD/transcriptions:/out" -v cybergraphe-transcription-cache:/cache registry.cybergraphe.fr/transcription:1.0.3 /in/ray-ban/ -s auto --names '{"S1":"Alice","S2":"Bob"}'
docker run --rm -v "$PWD:/in:ro" -v "$PWD/transcriptions:/out" -v cybergraphe-transcription-cache:/cache registry.cybergraphe.fr/transcription:1.0.3 'https://exemple.invalid/video'
docker run --rm -v "$PWD:/in:ro" -v "$PWD/transcriptions:/out" -v cybergraphe-transcription-cache:/cache registry.cybergraphe.fr/transcription:1.0.3 /in/reunion.mp4 -s 2 -w
```

Le fichier `.srt` produit contient les sous-titres. Les options utiles sont `-l fr|en|auto`, `-m large-v3|medium`, `-s N|auto`, `-t "titre"`, `-w`, `-g 120`, `--compute-type int8` et `--threads N`. Pour conserver l'interface courte, installe aussi `skill/transcrire.sh` dans un dossier de commandes.

## Vocabulaire et corrections

Ajoutez `--prompt "Cybergraphe, diarisation, WebRTC"` à la commande de transcription pour indiquer à Whisper les noms propres et les termes attendus.

Après correction de `segments.json`, montez le dossier de sortie du premier passage et lancez la commande suivante.

```sh
docker run --rm -v "$PWD/transcriptions:/out" registry.cybergraphe.fr/transcription:1.0.3 --render-only -o /out -t "Entretien" --names '{"S1":"Animation","S2":"Invité"}'
```

`--render-only` relit `segments.json` dans le dossier indiqué par `-o` ou dans ses sous-dossiers `enregistrement-N/`. Il réécrit les fichiers Markdown, CSV, SRT et TXT sans modifier le JSON. Aucun média, téléchargement ou modèle n’est nécessaire.

## Installer le skill Claude Code

```sh
docker run --rm -v ~/.claude/skills:/export registry.cybergraphe.fr/transcription:1.0.3 --export-skill /export/transcription
```

## Stack technique

Tout tourne sur CPU, dans un seul container, sans GPU ni service en ligne pendant la transcription. Voici ce qui est embarqué et d'où cela vient.

| Brique | Rôle | Version | Source |
|---|---|---|---|
| Debian 13 + Python 3.11 (`python:3.11-slim`) | base de l'image | 3.11 | Docker Hub |
| ffmpeg | décodage audio/vidéo, conversion en WAV 16 kHz mono | 7.1 | paquet Debian |
| faster-whisper | reconnaissance vocale (moteur CTranslate2 4.8) | 1.2.1 | PyPI |
| Modèle Whisper `large-v3` (défaut) ou `medium` | poids du modèle de transcription, quantifiés int8 au chargement | conversion Systran | Hugging Face, dépôt `Systran/faster-whisper-large-v3` |
| resemblyzer | empreintes de voix (embeddings) pour séparer les locuteurs | 0.1.4 | PyPI, poids embarqués dans le paquet |
| scikit-learn | regroupement des empreintes (clustering agglomératif, distance cosinus, moyenne, seuil 0,55 en mode `auto`) | 1.9.1 | PyPI |
| librosa | hauteur de voix (algorithme pyin, 80 à 500 Hz) donnée à titre indicatif par locuteur | 0.11.0 | PyPI |
| torch (build CPU) | dépendance de resemblyzer | 2.8.0 | index PyTorch CPU |
| yt-dlp | téléchargement des URL (YouTube, podcasts, réseaux sociaux) | 2026.7.4 | PyPI |

Paramètres de transcription : faisceau de recherche (`beam_size`) 5, filtre de silence VAD activé, langue détectée automatiquement sauf option `-l`. Le container tourne sous un utilisateur non root (uid 1000) et le modèle est mis en cache dans le volume `/cache` (`HF_HOME`).

Aucun modèle n'est dans l'image : le premier lancement télécharge `large-v3` (environ 3 Go) depuis Hugging Face, une seule fois. Ce téléchargement se fait sans compte ; Hugging Face renvoie alors un avertissement `You are sending unauthenticated requests to the HF Hub` que le client affiche tel quel. Il est sans conséquence. En cas de limite de débit (erreur 429, IP partagée), passez un jeton de lecture gratuit avec `-e HF_TOKEN=hf_…` ; le wrapper du skill transmet la variable `HF_TOKEN` de votre shell si elle existe. Ensuite, le seul trafic sortant possible est celui de yt-dlp quand vous donnez une URL. Vos fichiers audio et le texte produit ne quittent jamais la machine.

Le pipeline, dans l'ordre : regroupement des fichiers auto-découpés (`group_parts.py`, horodatage du nom de fichier puis métadonnées), conversion ffmpeg, transcription faster-whisper, attribution optionnelle des locuteurs (resemblyzer + clustering + hauteur de voix), rendu Markdown, CSV, SRT, TXT et `segments.json`.

## Sorties et confidentialité

Chaque enregistrement contient `segments.json`, `parts.json` si nécessaire, un Markdown, un CSV séparé par `;`, un SRT, un TXT et le journal Whisper. Les données restent locales, sauf le téléchargement initial du modèle depuis Hugging Face et le téléchargement d'une URL demandé à yt-dlp. Le verbatim est une sortie automatique à relire et ne doit pas transformer une attribution de voix incertaine en certitude.

## Construction locale

```sh
docker build -t transcription .
```

La licence est MIT, titulaire Cybergraphe SASU, 2026.
