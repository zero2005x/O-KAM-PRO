TOOLCHAIN_DIR ?= $(HOME)/.cache/okam-toolchains/mips32el--uclibc--stable
CROSS_CC      ?= $(TOOLCHAIN_DIR)/bin/mipsel-buildroot-linux-uclibc-gcc
CROSS_STRIP   ?= $(TOOLCHAIN_DIR)/bin/mipsel-buildroot-linux-uclibc-strip
SDK_INC       ?= /home/kali/O-KAM-PRO/research/ingenic-t31-sdk/include
IMP_LIB_DIR   ?= $(HOME)/.cache/okam-toolchains/ingenic-lib/T31/lib/1.1.5-zrt/uclibc/4.7.2

HOST_CC       ?= gcc

SRCS := src/main.c src/config.c src/sha256.c src/hichannel.c src/capture.c src/uploader.c
MIPS_SRCS := $(SRCS)

MIPS_CFLAGS := -march=mips32r2 -mabi=32 -mhard-float -mnan=legacy \
               -Os -Wall -Wextra -DOKAM_USE_IMP -I$(SDK_INC) -Isrc
MIPS_LDFLAGS := -static -Wl,--start-group \
                $(IMP_LIB_DIR)/libimp.a $(IMP_LIB_DIR)/libalog.a $(IMP_LIB_DIR)/libsysutils.a \
                -Wl,--end-group -lpthread -lm -lrt -ldl

HOST_CFLAGS := -O2 -Wall -Wextra -Isrc
HOST_LDFLAGS := -lpthread

.PHONY: all mips host clean

all: mips host

build:
	mkdir -p build

mips: build
	$(CROSS_CC) $(MIPS_CFLAGS) $(MIPS_SRCS) $(MIPS_LDFLAGS) -o build/okam-fw.unstripped
	cp build/okam-fw.unstripped build/okam-fw
	$(CROSS_STRIP) --strip-all build/okam-fw
	ls -lh build/okam-fw

host: build
	$(HOST_CC) $(HOST_CFLAGS) $(SRCS) $(HOST_LDFLAGS) -o build/okam-fw-host
	ls -lh build/okam-fw-host

clean:
	rm -rf build
