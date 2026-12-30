#pragma once

#include <stdbool.h>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

typedef SRWLOCK tb_mutex_t;
#define TB_MUTEX_INIT SRWLOCK_INIT

static inline bool tb_mutex_init(tb_mutex_t *m) { InitializeSRWLock(m); return true; }
static inline void tb_mutex_destroy(tb_mutex_t *m) { (void)m; }
static inline bool tb_mutex_lock(tb_mutex_t *m) { AcquireSRWLockExclusive(m); return true; }
static inline bool tb_mutex_trylock(tb_mutex_t *m) { return TryAcquireSRWLockExclusive(m) != 0; }
static inline void tb_mutex_unlock(tb_mutex_t *m) { ReleaseSRWLockExclusive(m); }

typedef INIT_ONCE tb_once_t;
#define TB_ONCE_INIT INIT_ONCE_STATIC_INIT

static inline BOOL CALLBACK tb_once_trampoline(PINIT_ONCE once, PVOID fn, PVOID *ctx) {
    (void)once;
    (void)ctx;
    ((void (*)(void))fn)();
    return TRUE;
}

static inline void tb_call_once(tb_once_t *o, void (*fn)(void)) {
    InitOnceExecuteOnce(o, tb_once_trampoline, (PVOID)fn, NULL);
}
#else
#include <pthread.h>

typedef pthread_mutex_t tb_mutex_t;
#define TB_MUTEX_INIT PTHREAD_MUTEX_INITIALIZER

static inline bool tb_mutex_init(tb_mutex_t *m) { return pthread_mutex_init(m, NULL) == 0; }
static inline void tb_mutex_destroy(tb_mutex_t *m) { pthread_mutex_destroy(m); }
static inline bool tb_mutex_lock(tb_mutex_t *m) { return pthread_mutex_lock(m) == 0; }
static inline bool tb_mutex_trylock(tb_mutex_t *m) { return pthread_mutex_trylock(m) == 0; }
static inline void tb_mutex_unlock(tb_mutex_t *m) { pthread_mutex_unlock(m); }

typedef pthread_once_t tb_once_t;
#define TB_ONCE_INIT PTHREAD_ONCE_INIT

static inline void tb_call_once(tb_once_t *o, void (*fn)(void)) { pthread_once(o, fn); }
#endif
