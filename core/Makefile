# ============================================================================
# OWNER: Amna Durrani (F2024266095)  -  Sprint 1 task, due Day 4
# Makefile for campusbookd, the CampusBook OS core.
#
#   make          build ./campusbookd
#   make test     build, then run tests/test_core.sh
#   make stress   build, then run scripts/stress.sh (many clients at once)
#   make clean    remove build output
#
# Sources are found in ./src if that folder exists, otherwise in ./ (flat).
# Override the compiler or flags on the command line, e.g.  make CXX=clang++
# ============================================================================

CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -pthread
LDFLAGS  ?= -pthread

SRCDIR := $(if $(wildcard src/main.cpp),src,.)
BUILD  := build
BIN    := campusbookd

SRCS := main server protocol engine resource thread_pool util
OBJS := $(addprefix $(BUILD)/,$(addsuffix .o,$(SRCS)))
DEPS := $(OBJS:.o=.d)

.PHONY: all test stress clean

all: $(BIN)

$(BIN): $(OBJS)
	$(CXX) $(OBJS) -o $@ $(LDFLAGS)

# -MMD -MP: write header dependencies so editing a .h rebuilds what includes it.
$(BUILD)/%.o: $(SRCDIR)/%.cpp | $(BUILD)
	$(CXX) $(CXXFLAGS) -MMD -MP -c $< -o $@

$(BUILD):
	mkdir -p $(BUILD)

test: $(BIN)
	./tests/test_core.sh
	./tests/test_restore.sh

stress: $(BIN)
	./scripts/stress.sh

clean:
	rm -rf $(BUILD) $(BIN)

-include $(DEPS)
