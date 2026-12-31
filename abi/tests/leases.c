// A competing callback must not wait for the model held by this worker.
#include "../internal.h"
#include <assert.h>

#ifdef _WIN32
static HANDLE ready, done;

static DWORD WINAPI hold(LPVOID model) {
    assert(acquire_model(model));
    SetEvent(ready);
    // Safety valve for a regression. A blocking caller would acquire the
    // released lock and fail the assertion instead of hanging the test.
    WaitForSingleObject(done, 5000);
    release_model(model);
    return 0;
}

int main(void) {
    Model a = {.lease = TB_MUTEX_INIT}, b = {.lease = TB_MUTEX_INIT};
    ready = CreateEventA(NULL, TRUE, FALSE, NULL);
    done = CreateEventA(NULL, TRUE, FALSE, NULL);
    assert(ready && done);
    assert(acquire_model(&a));
    HANDLE worker = CreateThread(NULL, 0, hold, &b, 0, NULL);
    assert(worker);
    WaitForSingleObject(ready, INFINITE);
    assert(!acquire_model(&b));
    SetEvent(done);
    WaitForSingleObject(worker, INFINITE);
    CloseHandle(worker);
    assert(acquire_model(&b));
    release_model(&b);
    release_model(&a);
    CloseHandle(done);
    CloseHandle(ready);
}
#else
#include <time.h>

typedef struct {
    pthread_mutex_t mu;
    pthread_cond_t cv;
    bool set;
} Event;

static Event ready = {PTHREAD_MUTEX_INITIALIZER, PTHREAD_COND_INITIALIZER, false};
static Event done = {PTHREAD_MUTEX_INITIALIZER, PTHREAD_COND_INITIALIZER, false};

static void signal_event(Event *e) {
    pthread_mutex_lock(&e->mu);
    e->set = true;
    pthread_cond_signal(&e->cv);
    pthread_mutex_unlock(&e->mu);
}

static void wait_event(Event *e, int timeout_sec) {
    pthread_mutex_lock(&e->mu);
    if (timeout_sec > 0) {
        struct timespec ts;
        clock_gettime(CLOCK_REALTIME, &ts);
        ts.tv_sec += timeout_sec;
        while (!e->set) {
            if (pthread_cond_timedwait(&e->cv, &e->mu, &ts) != 0) break;
        }
    } else {
        while (!e->set) pthread_cond_wait(&e->cv, &e->mu);
    }
    pthread_mutex_unlock(&e->mu);
}

static void *hold(void *model) {
    assert(acquire_model(model));
    signal_event(&ready);
    // Safety valve for a regression. A blocking caller would acquire the
    // released lock and fail the assertion instead of hanging the test.
    wait_event(&done, 5);
    release_model(model);
    return NULL;
}

int main(void) {
    Model a = {.lease = TB_MUTEX_INIT}, b = {.lease = TB_MUTEX_INIT};
    pthread_t worker;
    assert(acquire_model(&a));
    assert(!pthread_create(&worker, NULL, hold, &b));
    wait_event(&ready, 0);
    assert(!acquire_model(&b));
    signal_event(&done);
    assert(!pthread_join(worker, NULL));
    assert(acquire_model(&b));
    release_model(&b);
    release_model(&a);
}
#endif
