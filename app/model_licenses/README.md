<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Model attribution

Whisper code and weights: Copyright (c) 2022 OpenAI, MIT License.
The unchanged license is in `whisper-LICENSE.txt`, obtained from
https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/LICENSE.
The selected CTranslate2 conversions are by Dropbox Dash (`large-v3-turbo`) and
SYSTRAN (`small`); both model cards declare MIT. Conversion changes the storage
format. This project does not train or modify the model weights.

The noScribe worker includes pyannote's `speaker-diarization-community-1` pipeline
(including segmentation and PLDA) and the WeSpeaker VoxCeleb ResNet34-LM embedding.
The upstream model cards declare CC BY 4.0, not the MIT license of pyannote's code.
The CC BY 4.0 legal text is in `CC-BY-4.0.txt`, obtained from the SPDX license list
at https://github.com/spdx/license-list-data/blob/main/text/CC-BY-4.0.txt
(SHA-256 `d557539df68e771cc1eedcc91d13f70fca930e508d11eedcafa4b15db49e3744`).
Canonical terms: https://creativecommons.org/licenses/by/4.0/legalcode.

Attribution: pyannote / Hervé Bredin and Alexis Plaquet (segmentation), the
WeSpeaker authors (Hongji Wang et al., embedding), and the BUT Speech@FIT group
(PLDA/VBx; Federico Landini et al.; integration by Jiangyu Han and Petr Pálka).
noScribe adapts the pipeline configuration to local model paths. This project
uses that pinned upstream copy unchanged, locally on the CPU.

Model cards, provenance and citations:

- https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo
- https://huggingface.co/Systran/faster-whisper-small
- https://huggingface.co/pyannote/speaker-diarization-community-1
- https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM
- https://github.com/kaixxx/noScribe/tree/ba3173e67fe472859d8f60e8f32eae09f829e1af/pyannote

The project AGPL does not replace these model licenses. User recordings and
transcripts are not licensed under any of these licenses by using the application.
