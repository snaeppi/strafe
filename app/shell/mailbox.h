#pragma once
#include <mutex>
#include <utility>
#include <vector>

namespace strafe {

// Hands values from any thread to one receiver, in order. The lock is held only to move pointers.
template <class T>
class Mailbox {
public:
    void post(T value) {
        const std::lock_guard lock(mutex_);
        values_.push_back(std::move(value));
    }
    void take(std::vector<T>& into) {
        into.clear();
        const std::lock_guard lock(mutex_);
        std::swap(into, values_);
    }

private:
    std::mutex mutex_;
    std::vector<T> values_;
};

}  // namespace strafe
