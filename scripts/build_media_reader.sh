#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
# APT authenticates the FFmpeg source against the Debian release metadata.
sed 's/^Types: deb$/Types: deb-src/' /etc/apt/sources.list.d/debian.sources > /etc/apt/sources.list.d/media-source.sources
apt-get update
apt-get install -y --no-install-recommends build-essential dpkg-dev pkg-config xz-utils
mkdir -p /build /reader
cd /build
apt-get source ffmpeg
cd ffmpeg-*/
dpkg-parsechangelog -S Version > /reader/SOURCE_VERSION
cp COPYING.LGPLv2.1 /reader/
# Only inherited descriptors can be opened. XML, external libraries, manifest
# readers, devices and network protocols are absent from these two programs.
./configure --disable-autodetect --disable-everything --disable-network --disable-libxml2 \
    --disable-doc --disable-debug --disable-x86asm --disable-ffplay --disable-swscale \
    --enable-ffmpeg --enable-ffprobe --enable-protocol=fd,pipe \
    --enable-demuxer=aac,amr,flac,matroska,mov,mp3,mpegts,ogg,wav \
    --enable-decoder='aac,aac_latm,ac3,eac3,alac,amrnb,amrwb,flac,mp1,mp2,mp3,opus,vorbis,speex,ilbc,pcm_*,adpcm_*' \
    --enable-parser=aac,aac_latm,ac3,flac,mpegaudio,opus,vorbis \
    --enable-encoder=pcm_s16le --enable-muxer=pcm_s16le \
    --enable-filter=aresample,aformat,anull,atrim
make -j4 ffmpeg ffprobe
for program in ffmpeg ffprobe; do
    install -m 0755 "$program" "/reader/$program"
    # Fail closed if a future configure change introduces a runtime dependency.
    ldd "$program" | awk '/=>/ && $1 !~ /^(libc|libm)\.so\./ { bad=1 } END { exit bad }'
done
test "$(./ffmpeg -v quiet -protocols | sed -e '/:$/d' -e 's/^ *//' | sort -u | tr '\n' ' ')" = 'fd pipe '
