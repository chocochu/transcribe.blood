// A competing callback must not wait for the model held by this worker.
#include "../internal.h"
#include <assert.h>
#include <dispatch/dispatch.h>

static dispatch_semaphore_t ready, done;

static void *hold(void *model) {
    assert(acquire_model(model));
    dispatch_semaphore_signal(ready);
    // Safety valve for a regression. A blocking caller would acquire the
    // released lock and fail the assertion instead of hanging the test.
    dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC));
    release_model(model);
    return NULL;
}

int main(void) {
    Model a = {.lease = PTHREAD_MUTEX_INITIALIZER}, b = {.lease = PTHREAD_MUTEX_INITIALIZER};
    ready = dispatch_semaphore_create(0);
    done = dispatch_semaphore_create(0);
    pthread_t worker;
    assert(acquire_model(&a));
    assert(!pthread_create(&worker, NULL, hold, &b));
    dispatch_semaphore_wait(ready, DISPATCH_TIME_FOREVER);
    assert(!acquire_model(&b));
    dispatch_semaphore_signal(done);
    assert(!pthread_join(worker, NULL));
    assert(acquire_model(&b));
    release_model(&b);
    release_model(&a);
    dispatch_release(done);
    dispatch_release(ready);
}
