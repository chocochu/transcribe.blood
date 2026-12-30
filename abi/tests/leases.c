// A competing callback must not wait for the model held by this worker.
#include "../internal.h"
#include <assert.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static bool ready, done;

static void set(bool *flag) {
    pthread_mutex_lock(&lock);
    *flag = true;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&lock);
}

static void wait_for(bool *flag, int seconds) {
    struct timespec end;
    clock_gettime(CLOCK_REALTIME, &end);
    end.tv_sec += seconds;
    pthread_mutex_lock(&lock);
    while (!*flag && !pthread_cond_timedwait(&changed, &lock, &end)) {}
    pthread_mutex_unlock(&lock);
}

static void *hold(void *model) {
    assert(acquire_model(model));
    set(&ready);
    // Safety valve for a regression. A blocking caller would acquire the
    // released lock and fail the assertion instead of hanging the test.
    wait_for(&done, 5);
    release_model(model);
    return NULL;
}

int main(void) {
    Model a = {.lease = PTHREAD_MUTEX_INITIALIZER}, b = {.lease = PTHREAD_MUTEX_INITIALIZER};
    pthread_t worker;
    assert(acquire_model(&a));
    assert(!pthread_create(&worker, NULL, hold, &b));
    wait_for(&ready, 60);
    assert(ready);
    assert(!acquire_model(&b));
    set(&done);
    assert(!pthread_join(worker, NULL));
    assert(acquire_model(&b));
    release_model(&b);
    release_model(&a);
}
