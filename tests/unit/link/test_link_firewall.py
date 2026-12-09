import pytest

from fultos.link.firewall import rule_args


def test_inbound_rule_is_limited_to_the_selected_tcp_port_and_local_subnet() -> None:
    rule = rule_args(8766)
    assert "dir=in action=allow protocol=TCP localport=8766 remoteip=localsubnet" in rule
    assert "profile=any" in rule
    for invalid in (0, 65536, "8766 remoteip=any"):
        with pytest.raises(ValueError):
            rule_args(invalid)
