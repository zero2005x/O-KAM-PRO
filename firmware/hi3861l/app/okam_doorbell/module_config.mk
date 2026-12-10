ALL_LIBS := okam_doorbell
okam_doorbell_srcs := init src
CCFLAGS += -DLWIP_ENABLE_DIAG_CMD=0
CCFLAGS += -I$(MAIN_TOPDIR)/app/okam_doorbell/include -I$(MAIN_TOPDIR)/app/okam_doorbell/init -I$(MAIN_TOPDIR)/app/okam_doorbell/src -I$(MAIN_TOPDIR)/config/app -I$(MAIN_TOPDIR)/config/diag
